"""WS stream ingestor (docs_protocol s4, cb_stream-ingestor).

State machine:
  connect: mint wst- ticket -> WS /ws/company/stream?ticket=&after_seq=<last contiguous seq>
  hello:   first boot -> adopt epoch; epoch changed or latest_seq < ours -> epoch reset (cursor 0, HTTP backfill
           from 0, cold recovery); ring no longer holds our next seq -> unrecoverable eviction gap (+ cold recovery)
  packet:  seq == last+1 -> persist + advance cursor atomically; seq <= last -> dedupe; seq > last+1 -> gap,
           HTTP backfill loop over GET /v1/company/stream, mark what could not be recovered
  stream_lagged -> HTTP backfill loop
  disconnect / error -> capped backoff 0.5 -> 1 -> 2 -> 5 s, new ticket every time
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import Any

import websockets

from .bus import Bus
from .client import ApiError, GameClient
from .config import Settings
from .db import Store, dumps
from .persist import PacketWriter

log = logging.getLogger("mission_control.ingestor")
BACKOFF_STEPS = (0.5, 1.0, 2.0, 5.0)
COMPACT_FREE, COMPACT_WINDOW = 2, 16
FULL_FREE, FULL_WINDOW = 1, 32


class Reconnect(Exception):
    pass


class DsnGuard:
    """Cold-recovery pulls of /v1/company/telemetry and /v1/company/state are DSN-metered
    (2 compact free / 16 ticks, 1 full free / 32 ticks). We never poll them; we pull at most one snapshot per
    bootstrap / epoch reset / unrecoverable gap, and only inside the free quota unless MC_ALLOW_PAID_DSN=1."""

    def __init__(self, settings: Settings, store: Store, client: GameClient, bus: Bus):
        self.s, self.store, self.client, self.bus = settings, store, client, bus
        self.last_auto_tick: int | None = None
        self.skipped = 0

    def usage(self, tick: int) -> dict:
        c = self.store.one("SELECT COUNT(*) AS n FROM dsn_calls WHERE compact=1 AND http_status=200 AND tick > ?",
                           (tick - COMPACT_WINDOW,))["n"]
        f = self.store.one("SELECT COUNT(*) AS n FROM dsn_calls WHERE compact=0 AND http_status=200 AND tick > ?",
                           (tick - FULL_WINDOW,))["n"]
        tot = self.store.one("SELECT COUNT(*) AS n, SUM(CASE WHEN within_free_quota=0 THEN 1 ELSE 0 END) AS paid "
                             "FROM dsn_calls WHERE http_status=200")
        return {"compact_used": c, "compact_free": COMPACT_FREE, "compact_window_ticks": COMPACT_WINDOW,
                "full_used": f, "full_free": FULL_FREE, "full_window_ticks": FULL_WINDOW,
                "total_calls": tot["n"] or 0, "paid_calls": tot["paid"] or 0, "skipped_to_save_cash": self.skipped,
                "allow_paid": self.s.allow_paid_dsn}

    async def cold_recovery(self, reason: str, tick: int, epoch: int | None, prefer_full: bool = False,
                            force: bool = False) -> dict:
        if not force and reason != "epoch_reset" and self.last_auto_tick is not None and tick - self.last_auto_tick < COMPACT_WINDOW:
            return {"done": False, "why": "debounced (one automatic cold recovery per 16 ticks)"}
        u = self.usage(tick)
        full_free = u["full_used"] < FULL_FREE
        compact_free = u["compact_used"] < COMPACT_FREE
        if prefer_full and full_free:
            path, params, compact, free = "/v1/company/state", None, 0, True
        elif compact_free:
            path, params, compact, free = "/v1/company/telemetry", None, 1, True
        elif self.s.allow_paid_dsn:
            path, params, compact, free = "/v1/company/telemetry", None, 1, False
        else:
            self.skipped += 1
            self.store.trigger("dsn_skipped", reason, tick, f"Cold recovery ({reason}) skipped: free DSN quota used up", "warning")
            return {"done": False, "why": "free DSN quota exhausted; set MC_ALLOW_PAID_DSN=1 to pay"}
        self.last_auto_tick = tick
        status = 0
        try:
            body = await self.client.get(path, params=params, retries=False)
            status = 200
        except ApiError as exc:
            status = exc.status
            body = None
        except Exception:
            body = None
        self.store.execute("INSERT INTO dsn_calls (tick, called_at, endpoint, compact, within_free_quota, reason, http_status) "
                           "VALUES (?,?,?,?,?,?,?)", (tick, time.time(), path, compact, int(free), reason, status))
        if body is not None:
            self.store.execute("INSERT INTO state_snapshots (tick, stream_epoch, fetched_at, endpoint, compact, reason, body_json) "
                               "VALUES (?,?,?,?,?,?,?)", (body.get("tick", tick), epoch, time.time(), path, compact, reason, dumps(body)))
            self.bus.publish("snapshot", endpoint=path, reason=reason, tick=tick)
        return {"done": body is not None, "endpoint": path, "status": status, "free": free}


class StreamIngestor:
    def __init__(self, settings: Settings, store: Store, client: GameClient, bus: Bus, writer: PacketWriter,
                 dsn: DsnGuard, recv_timeout: float = 20.0):
        self.s, self.store, self.client, self.bus, self.writer, self.dsn = settings, store, client, bus, writer, dsn
        self.recv_timeout = recv_timeout
        cur = store.get_cursor()
        self.epoch: int | None = cur[0] if cur else None
        self.last_seq: int = cur[1] if cur else 0
        self.last_tick: int | None = None
        self.state = "idle"
        self.connected_since: float | None = None
        self.last_packet_at: float | None = None
        self.last_error: str | None = None
        self.server_latest_seq: int | None = None
        self.last_hello: dict | None = None
        self._arrivals: deque[float] = deque()
        self.stats = {"packets_received": 0, "inserted": 0, "duplicates": 0, "gaps_detected": 0,
                      "gap_seqs_missing": 0, "gap_seqs_recovered": 0, "gap_seqs_unrecoverable": 0,
                      "backfill_calls": 0, "backfill_packets": 0, "lagged_frames": 0, "reconnects": 0,
                      "epoch_resets": 0, "hello_frames": 0}
        self._stop = asyncio.Event()
        self._ws = None

    # ---------- public ----------
    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        attempt = 0
        while not self._stop.is_set():
            try:
                self.state = "connecting"
                await self._session()
                attempt = 0 if self.connected_since else attempt
            except asyncio.CancelledError:
                raise
            except ApiError as exc:
                self.last_error = str(exc)
                self.state = "auth_error" if exc.status in (401, 403) else "backoff"
            except Exception as exc:  # network, protocol, Reconnect
                self.last_error = f"{type(exc).__name__}: {exc}"
            self.connected_since = None
            if self._stop.is_set():
                break
            delay = BACKOFF_STEPS[min(attempt, len(BACKOFF_STEPS) - 1)]
            attempt += 1
            self.stats["reconnects"] += 1
            if self.state != "auth_error":
                self.state = "backoff"
            self.bus.publish("ingestor", health=self.health())
            log.warning("stream reconnect in %.1fs (%s)", delay, self.last_error)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
        self.state = "stopped"

    def health(self) -> dict[str, Any]:
        now = time.time()
        while self._arrivals and now - self._arrivals[0] > 10.0:
            self._arrivals.popleft()
        tick = self.last_tick or 0
        lag = (self.server_latest_seq - self.last_seq) if self.server_latest_seq is not None else None
        open_gaps = self.store.one("SELECT COUNT(*) AS n FROM stream_gaps WHERE unrecoverable=1") or {"n": 0}
        return {
            "state": self.state, "connected": self.state == "streaming",
            "connected_since": self.connected_since, "stream_epoch": self.epoch, "last_seq": self.last_seq,
            "server_latest_seq": self.server_latest_seq, "seq_lag": lag, "last_tick": self.last_tick,
            "packets_per_sec": round(len(self._arrivals) / 10.0, 2),
            "last_packet_age_s": round(now - self.last_packet_at, 2) if self.last_packet_at else None,
            "last_error": self.last_error, "unrecoverable_gaps": open_gaps["n"], **self.stats,
            "dsn": self.dsn.usage(tick), "api_url": self.s.api_url,
        }

    # ---------- session ----------
    async def _session(self) -> None:
        ticket = await self.client.ws_ticket()
        after = self.last_seq if self.epoch is not None else 0
        url = f"{self.s.ws_url}/ws/company/stream?ticket={ticket}&after_seq={after}"
        async with websockets.connect(url, ping_interval=20, ping_timeout=20, max_size=64 * 1024 * 1024,
                                      open_timeout=10, close_timeout=2) as ws:
            self._ws = ws
            self.connected_since = time.time()
            self.state = "streaming"
            self.last_error = None
            while not self._stop.is_set():
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=self.recv_timeout)
                except asyncio.TimeoutError:
                    paused = self.store.one("SELECT paused FROM health_snapshots ORDER BY fetched_at DESC LIMIT 1")
                    if paused and paused["paused"]:
                        continue  # server clock paused: silence is expected
                    raise Reconnect(f"no frame for {self.recv_timeout:.0f}s")
                await self.handle(json.loads(raw))

    async def handle(self, msg: dict) -> None:
        kind = msg.get("kind")
        if kind == "hello":
            await self._on_hello(msg)
        elif kind == "stream_lagged":
            self.stats["lagged_frames"] += 1
            self.server_latest_seq = msg.get("latest_seq", self.server_latest_seq)
            gid = self.store.record_gap(self.epoch or 0, self.last_seq + 1, max(self.last_seq + 1, msg.get("latest_seq") or 0),
                                        "stream_lagged", self.last_tick)
            self.stats["gaps_detected"] += 1
            await self.backfill(self.last_seq, reason="stream_lagged")
            self._account_gap(gid)
        elif "seq" in msg:
            await self._on_packet(msg)

    async def _on_hello(self, h: dict) -> None:
        self.stats["hello_frames"] += 1
        self.last_hello = h
        self.store.kv_set("last_hello", h)
        srv_epoch, latest = h.get("stream_epoch", 0), h.get("latest_seq", 0)
        self.server_latest_seq = latest
        if h.get("current_tick") is not None:
            self.last_tick = max(self.last_tick or 0, h["current_tick"]) if self.epoch == srv_epoch else h["current_tick"]
        if self.epoch is None:
            self.epoch, self.last_seq = srv_epoch, 0
            self.store.record_epoch(srv_epoch, h, None, None)
            self.store.set_cursor(srv_epoch, 0)
            self.store.trigger("ingestor_bootstrap", str(srv_epoch), h.get("current_tick"), f"First connect, epoch {srv_epoch}")
            # history evicted before our very first connect is not a gap: start the cursor at the ring's floor
            self._set_floor(h.get("min_available_seq"))
            await self.backfill(self.last_seq, reason="bootstrap")
            await self.dsn.cold_recovery("bootstrap", h.get("current_tick") or 0, srv_epoch)
        elif srv_epoch != self.epoch or latest < self.last_seq:
            prev = (self.epoch, self.last_seq)
            self.stats["epoch_resets"] += 1
            if srv_epoch == self.epoch:
                archived = self.store.archive_epoch(srv_epoch)
                self.store.trigger("epoch_archived", str(archived), h.get("current_tick"),
                                   f"Server restarted seq inside epoch {srv_epoch}; old rows moved to epoch {archived}", "warning")
                prev = (archived, self.last_seq)
            self.epoch, self.last_seq = srv_epoch, 0
            self.last_tick = h.get("current_tick")
            self.store.record_epoch(srv_epoch, h, prev[0], prev[1])
            self.store.set_cursor(srv_epoch, 0)
            self.store.trigger("epoch_reset", str(srv_epoch), h.get("current_tick"),
                               f"Stream epoch {prev[0]} -> {srv_epoch} (was at seq {prev[1]}); re-bootstrapping", "warning",
                               {"previous_epoch": prev[0], "previous_last_seq": prev[1], "hello": h})
            self.bus.publish("epoch_reset", previous=prev[0], epoch=srv_epoch)
            min_avail = h.get("min_available_seq") or 0
            if min_avail > 1:  # new epoch already evicted packets we never saw
                await self._eviction_gap(min_avail, h.get("current_tick"))
            await self.backfill(self.last_seq, reason="epoch_reset")
            await self.dsn.cold_recovery("epoch_reset", h.get("current_tick") or 0, srv_epoch, prefer_full=True)
        else:
            self.store.record_epoch(srv_epoch, h, None, None)
            # ring no longer holds our next packet -> permanent hole
            min_avail = h.get("min_available_seq")
            if min_avail and self.last_seq + 1 < min_avail and latest >= min_avail:
                await self._eviction_gap(min_avail, h.get("current_tick"))

    def _set_floor(self, min_avail: int | None) -> None:
        if min_avail and min_avail - 1 > self.last_seq:
            self.last_seq = min_avail - 1
            self.store.set_cursor(self.epoch or 0, self.last_seq)

    async def _eviction_gap(self, min_avail: int, tick: int | None) -> None:
        start, end = self.last_seq + 1, min_avail - 1
        gid = self.store.record_gap(self.epoch or 0, start, end, "buffer_evicted", tick)
        self.stats["gaps_detected"] += 1
        self._account_gap(gid)
        self.last_seq = end
        self.store.set_cursor(self.epoch or 0, self.last_seq)
        self.last_seq = self.store.contiguous_from(self.epoch or 0, self.last_seq)
        self.store.set_cursor(self.epoch or 0, self.last_seq)
        self.store.trigger("stream_gap", f"{start}-{end}", tick, f"Seqs {start}..{end} evicted from the 16-tick ring (lost)",
                           "warning", {"from_seq": start, "to_seq": end})
        await self.dsn.cold_recovery("eviction_gap", tick or self.last_tick or 0, self.epoch)

    async def _on_packet(self, p: dict) -> None:
        self.stats["packets_received"] += 1
        now = time.time()
        self.last_packet_at = now
        self._arrivals.append(now)
        seq = p["seq"]
        if seq > self.last_seq + 1:
            gid = self.store.record_gap(self.epoch or 0, self.last_seq + 1, seq - 1, "seq_jump", p.get("tick"))
            self.stats["gaps_detected"] += 1
            self._persist([p], "ws")
            await self.backfill(self.last_seq, reason="seq_jump", until_seq=seq - 1)
            self._account_gap(gid)
            if self.last_seq < seq:  # whatever is still missing is gone: skip the cursor past it
                self.last_seq = self.store.contiguous_from(self.epoch or 0, max(self.last_seq, seq - 1))
                self.store.set_cursor(self.epoch or 0, self.last_seq)
        else:
            self._persist([p], "ws")

    def _persist(self, packets: list[dict], source: str) -> int:
        epoch = self.epoch or 0
        ins, dup, new = self.writer.persist(epoch, packets, source)
        self.stats["inserted"] += ins
        self.stats["duplicates"] += dup
        if packets:
            mx = max(packets, key=lambda x: x["seq"])
            if mx.get("tick") is not None:
                self.last_tick = max(self.last_tick or 0, mx["tick"])
            if self.server_latest_seq is None or mx["seq"] > self.server_latest_seq:
                self.server_latest_seq = mx["seq"]
        before = self.last_seq
        self.last_seq = self.store.contiguous_from(epoch, self.last_seq)
        if self.last_seq != before:
            self.store.set_cursor(epoch, self.last_seq)
        for p in new:
            self._publish_packet(epoch, p)
        return ins

    def _publish_packet(self, epoch: int, p: dict) -> None:
        d = p.get("data") or {}
        kind = p.get("kind")
        if kind == "flight_playback":
            d = {k: v for k, v in d.items() if k not in ("telemetry", "booster_telemetry")}
        elif kind == "recon_geoscan":
            d = {k: v for k, v in d.items() if k != "cells"}
        self.bus.publish("packet", kind=kind, seq=p["seq"], tick=p.get("tick"), epoch=epoch, data=d)

    def _account_gap(self, gid: int) -> None:
        r = self.store.resolve_gap(gid)
        if r:
            self.stats["gap_seqs_missing"] += r["missing"]
            self.stats["gap_seqs_recovered"] += r["recovered"]
            self.stats["gap_seqs_unrecoverable"] += r["missing"] - r["recovered"]
            self.bus.publish("gap", **r)

    async def backfill(self, after_seq: int, reason: str, until_seq: int | None = None) -> int:
        """Loop GET /v1/company/stream?after_seq=&limit=1000 while has_more; dedupe by (epoch, seq)."""
        cursor = after_seq
        pages = 0
        while pages < 200:
            pages += 1
            self.stats["backfill_calls"] += 1
            page = await self.client.get("/v1/company/stream", params={"after_seq": cursor, "limit": 1000})
            if self.epoch is not None and page.get("stream_epoch") is not None and page["stream_epoch"] != self.epoch:
                raise Reconnect(f"epoch changed during backfill ({self.epoch} -> {page['stream_epoch']})")
            pkts = page.get("packets") or []
            self.server_latest_seq = page.get("latest_seq", self.server_latest_seq)
            floor = page.get("min_available_seq") or 0
            if pkts and self.last_seq + 1 < floor and pkts[0]["seq"] >= floor:
                if reason == "bootstrap":
                    self._set_floor(floor)
                elif reason in ("seq_jump", "stream_lagged"):
                    # the caller's gap row records the loss; skip the cursor past the hole and resync state
                    self._set_floor(floor)
                    await self.dsn.cold_recovery("eviction_gap", page.get("current_tick") or self.last_tick or 0, self.epoch)
                else:
                    await self._eviction_gap(floor, page.get("current_tick"))
            if pkts:
                self.stats["backfill_packets"] += len(pkts)
                self._persist(pkts, "http_backfill")
                cursor = max(cursor, max(p["seq"] for p in pkts))
            if not page.get("has_more") or not pkts or (until_seq is not None and cursor >= until_seq):
                break
        self.bus.publish("backfill", reason=reason, pages=pages, cursor=cursor)
        return cursor

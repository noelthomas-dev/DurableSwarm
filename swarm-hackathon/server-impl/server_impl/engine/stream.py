"""Per-company 16-tick stream ring buffer and live fan-out.

Implements docs_protocol §4–5:

* Every packet gets a monotonically increasing `seq` inside a `stream_epoch`.
* Packets older than COMPANY_HISTORY_WINDOW_TICKS (16) ticks are evicted.
* `GET /v1/company/stream?after_seq=N&limit=L` pages over what is retained.
* WebSocket subscribers get a bounded queue. When a slow consumer's queue is
  full, packets are dropped for that socket and the socket is later sent a
  `stream_lagged` control frame telling it how many it skipped, so it can
  backfill over HTTP.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from ..physics.constants import COMPANY_HISTORY_WINDOW_TICKS

SUBSCRIBER_QUEUE_MAX = 1024  # INVENTED: per-socket backlog before stream_lagged


@dataclass(eq=False)
class Subscriber:
    queue: asyncio.Queue
    skipped: int = 0


@dataclass
class CompanyStream:
    company_id: str
    epoch: int
    packets: deque = field(default_factory=deque)
    latest_seq: int = 0
    evicted_before_seq: int | None = None  # first seq still retained is > this
    evicted_before_tick: int | None = None
    subscribers: set = field(default_factory=set)

    # ------------------------------------------------------------------ write
    def emit(self, tick: int, kind: str, data: dict[str, Any]) -> dict:
        self.latest_seq += 1
        pkt = {"seq": self.latest_seq, "tick": tick, "kind": kind, "data": data}
        self.packets.append(pkt)
        for sub in list(self.subscribers):
            try:
                sub.queue.put_nowait(pkt)
            except asyncio.QueueFull:
                sub.skipped += 1
        return pkt

    def evict(self, current_tick: int) -> None:
        cutoff = current_tick - COMPANY_HISTORY_WINDOW_TICKS
        while self.packets and self.packets[0]["tick"] <= cutoff:
            old = self.packets.popleft()
            self.evicted_before_seq = old["seq"]
            self.evicted_before_tick = old["tick"]

    def reset(self, epoch: int) -> None:
        self.epoch = epoch
        self.packets.clear()
        self.latest_seq = 0
        self.evicted_before_seq = None
        self.evicted_before_tick = None

    # ------------------------------------------------------------------- read
    @property
    def min_available_seq(self) -> int:
        if self.packets:
            return self.packets[0]["seq"]
        return self.latest_seq + 1 if self.latest_seq else 0

    def gap_for(self, after_seq: int | None) -> tuple[int | None, int | None]:
        """Return (buffer_evicted_before_seq, tick) if the caller's cursor fell off the ring."""
        if after_seq is None or self.evicted_before_seq is None:
            return None, None
        if after_seq < self.evicted_before_seq:
            return self.evicted_before_seq, self.evicted_before_tick
        return None, None

    def after(self, after_seq: int, limit: int | None = None) -> list[dict]:
        out = []
        for p in self.packets:
            if p["seq"] > after_seq:
                out.append(p)
                if limit is not None and len(out) >= limit:
                    break
        return out

    def page(self, after_seq: int, limit: int, current_tick: int) -> dict:
        pkts = self.after(after_seq, limit + 1)
        has_more = len(pkts) > limit
        pkts = pkts[:limit]
        ev_seq, ev_tick = self.gap_for(after_seq)
        return {
            "company_id": self.company_id,
            "current_tick": current_tick,
            "stream_epoch": self.epoch,
            "retention_window_ticks": COMPANY_HISTORY_WINDOW_TICKS,
            "min_available_seq": self.min_available_seq,
            "latest_seq": self.latest_seq,
            "buffer_evicted_before_seq": ev_seq,
            "buffer_evicted_before_tick": ev_tick,
            "has_more": has_more,
            "packets": pkts,
        }

    def hello(self, current_tick: int, home_spaceport_id: str, after_seq: int | None) -> dict:
        ev_seq, ev_tick = self.gap_for(after_seq)
        return {
            "kind": "hello",
            "company_id": self.company_id,
            "current_tick": current_tick,
            "home_spaceport_id": home_spaceport_id,
            "stream_epoch": self.epoch,
            "latest_seq": self.latest_seq,
            "min_available_seq": self.min_available_seq,
            "retention_window_ticks": COMPANY_HISTORY_WINDOW_TICKS,
            "buffer_evicted_before_seq": ev_seq,
            "buffer_evicted_before_tick": ev_tick,
        }

    def lagged_frame(self, skipped: int) -> dict:
        return {
            "kind": "stream_lagged",
            "skipped": skipped,
            "latest_seq": self.latest_seq,
            "min_available_seq": self.min_available_seq,
            "hint": "Consumer lagged; poll GET /v1/company/stream?after_seq=N within 16 ticks to recover.",
        }

    # ----------------------------------------------------------- subscribers
    def subscribe(self, maxsize: int | None = None) -> Subscriber:
        sub = Subscriber(queue=asyncio.Queue(maxsize=maxsize or SUBSCRIBER_QUEUE_MAX))
        self.subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self.subscribers.discard(sub)

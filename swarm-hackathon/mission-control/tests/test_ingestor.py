"""Ingestor edge cases: idempotency, WS/backfill dedupe, seq-jump gap backfill, stream_lagged, eviction gaps,
epoch reset, DSN free-quota guard, typed tables for all 9 packet kinds, and reconnect against a real WS fake server."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest

from mission_control.bus import Bus
from mission_control.config import load_settings
from mission_control.db import Store
from mission_control.ingestor import DsnGuard, StreamIngestor
from mission_control.persist import PacketWriter

from fakes import FakeServer, Ring, StubClient, pulse


def make(tmp_path: Path, ring: Ring, **kw):
    s = load_settings(db_path=tmp_path / "t.db", token="sr-test", api_url="http://fake", **kw)
    store = Store(s.db_path)
    client = StubClient(ring)
    bus = Bus()
    writer = PacketWriter(store)
    dsn = DsnGuard(s, store, client, bus)
    ing = StreamIngestor(s, store, client, bus, writer, dsn)
    return ing, store, client


def count(store: Store, sql: str, params=()) -> int:
    return list(store.one(sql, params).values())[0]


def seqs(store: Store, epoch: int) -> list[int]:
    return [r["seq"] for r in store.query("SELECT seq FROM stream_packets WHERE stream_epoch=? ORDER BY seq", (epoch,))]


async def test_idempotent_persist(tmp_path):
    ring = Ring()
    ing, store, _ = make(tmp_path, ring)
    pkts = ring.advance(5)
    ing.epoch = 0
    ing._persist(pkts, "ws")
    ing._persist(pkts, "http_backfill")
    ing._persist(pkts[2:], "ws")
    assert count(store, "SELECT COUNT(*) FROM stream_packets") == 5
    assert count(store, "SELECT COUNT(*) FROM telemetry_pulses") == 5
    assert count(store, "SELECT COUNT(*) FROM assembly_vitals") == 10  # 2 assemblies x 5 pulses
    assert ing.stats["inserted"] == 5 and ing.stats["duplicates"] == 8
    assert store.get_cursor() == (0, 5)


async def test_bootstrap_backfill_then_ws_replay_dedupes(tmp_path):
    ring = Ring(epoch=3)
    ring.advance(10)
    ing, store, client = make(tmp_path, ring)
    await ing.handle(ring.hello(0))                   # first boot: adopt epoch, backfill ring over HTTP
    assert ing.epoch == 3 and ing.last_seq == 10
    for p in ring.packets:                            # the WS then replays the same seqs
        await ing.handle(p)
    for p in ring.advance(2):
        await ing.handle(p)
    assert seqs(store, 3) == list(range(1, 13))
    assert ing.stats["duplicates"] == 10
    assert store.get_cursor() == (3, 12)
    assert client.dsn_calls() == ["/v1/company/telemetry"]  # one free compact bootstrap snapshot, nothing else


async def test_bootstrap_after_eviction_is_not_a_gap(tmp_path):
    ring = Ring()
    ring.advance(40)                                   # seqs 1..24 already evicted before we ever connected
    ing, store, _ = make(tmp_path, ring)
    await ing.handle(ring.hello(0))
    assert ing.last_seq == 40
    assert seqs(store, 0) == list(range(25, 41))
    assert count(store, "SELECT COUNT(*) FROM stream_gaps") == 0


async def test_seq_jump_is_backfilled(tmp_path):
    ring = Ring()
    ing, store, _ = make(tmp_path, ring)
    await ing.handle(ring.hello(0))
    for p in ring.advance(3):
        await ing.handle(p)
    missing = ring.advance(3)                          # 4,5,6 never arrive on the socket
    live = ring.advance(1)[0]
    await ing.handle(live)
    assert [p["seq"] for p in missing] == [4, 5, 6]
    assert seqs(store, 0) == list(range(1, 8)) and ing.last_seq == 7
    g = store.one("SELECT * FROM stream_gaps")
    assert (g["from_seq"], g["to_seq"], g["reason"], g["recovered_count"], g["unrecoverable"]) == (4, 6, "seq_jump", 3, 0)


async def test_stream_lagged_backfills(tmp_path):
    ring = Ring()
    ing, store, client = make(tmp_path, ring)
    await ing.handle(ring.hello(0))
    ring.advance(9)
    await ing.handle({"kind": "stream_lagged", "skipped": 9, "latest_seq": ring.latest_seq, "min_available_seq": 1})
    assert ing.last_seq == 9 and seqs(store, 0) == list(range(1, 10))
    assert ing.stats["lagged_frames"] == 1
    assert any(p == "/v1/company/stream" for p, _ in client.calls)


async def test_paged_backfill_loops_has_more(tmp_path):
    ring = Ring(window=5000)
    ring.advance(2500)
    ing, store, client = make(tmp_path, ring)
    await ing.handle(ring.hello(0))
    assert ing.last_seq == 2500
    assert len([1 for p, _ in client.calls if p == "/v1/company/stream"]) == 3  # 1000 + 1000 + 500


async def test_eviction_gap_on_reconnect(tmp_path):
    ring = Ring()
    ing, store, client = make(tmp_path, ring)
    await ing.handle(ring.hello(0))
    for p in ring.advance(5):
        await ing.handle(p)
    ring.advance(30)                                    # we were offline > 16 ticks: 6..19 evicted
    await ing.handle(ring.hello(ing.last_seq))
    g = store.one("SELECT * FROM stream_gaps WHERE reason='buffer_evicted'")
    assert g and g["from_seq"] == 6 and g["to_seq"] == ring.min_available_seq - 1 and g["unrecoverable"] == 1
    for p in ring.packets:                              # WS replay of what is still retained
        await ing.handle(p)
    assert ing.last_seq == 35
    assert client.dsn_calls().count("/v1/company/telemetry") == 2  # bootstrap + eviction recovery (both free)


async def test_epoch_reset(tmp_path):
    ring = Ring(epoch=1)
    ing, store, client = make(tmp_path, ring)
    await ing.handle(ring.hello(0))
    for p in ring.advance(20):
        await ing.handle(p)
    assert ing.last_seq == 20
    ring.reset()                                        # server restart: epoch 2, seq restarts at 1
    ring.advance(4)
    await ing.handle(ring.hello(20))
    assert ing.epoch == 2 and ing.last_seq == 4
    assert seqs(store, 2) == [1, 2, 3, 4]
    assert seqs(store, 1) == list(range(1, 21))         # old-epoch rows kept, keyed separately
    assert store.get_cursor() == (2, 4)
    eps = store.query("SELECT stream_epoch, previous_epoch, previous_last_seq FROM stream_epochs ORDER BY stream_epoch")
    assert eps[-1] == {"stream_epoch": 2, "previous_epoch": 1, "previous_last_seq": 20}
    assert "/v1/company/state" in client.dsn_calls()   # full cold-recovery pull (free 1/32) after the reset
    assert count(store, "SELECT COUNT(*) FROM triggers WHERE kind='epoch_reset'") == 1
    for p in ring.advance(1):
        await ing.handle(p)
    assert ing.last_seq == 5


async def test_epoch_reset_detected_by_latest_seq_below_cursor(tmp_path):
    ring = Ring(epoch=0)
    ing, store, _ = make(tmp_path, ring)
    await ing.handle(ring.hello(0))
    for p in ring.advance(10):
        await ing.handle(p)
    ring.packets, ring.latest_seq, ring.evicted_before_seq = [], 0, None  # same epoch number, seq restarted
    ring.advance(2)
    await ing.handle(ring.hello(10))
    assert ing.stats["epoch_resets"] == 1 and ing.last_seq == 2


async def test_dsn_guard_never_exceeds_free_quota(tmp_path):
    ring = Ring()
    ing, store, client = make(tmp_path, ring)
    r = [await ing.dsn.cold_recovery("manual", 100, 0, force=True) for _ in range(3)]
    assert [x["done"] for x in r] == [True, True, False]
    assert client.dsn_calls() == ["/v1/company/telemetry"] * 2
    full = [await ing.dsn.cold_recovery("manual", 100, 0, prefer_full=True, force=True) for _ in range(2)]
    assert full[0]["endpoint"] == "/v1/company/state" and not full[1]["done"]
    u = ing.dsn.usage(100)
    assert (u["compact_used"], u["full_used"], u["paid_calls"]) == (2, 1, 0)
    assert ing.dsn.usage(140)["compact_used"] == 0  # the 16-tick window slides


async def test_all_packet_kinds_typed(tmp_path):
    ring = Ring()
    ing, store, _ = make(tmp_path, ring)
    ing.writer.company_id = "co-a1b2c3"
    await ing.handle(ring.hello(0))
    samples = [
        ("action_receipt", {"company_id": "co-a1b2c3", "ok": False, "summary": "no", "created_id": None, "tick": 1, "kind": "launch_transit"}),
        ("command_queued", {"command_id": "cmd-1", "target_node": "shackleton_rim", "queued_tick": 1, "queued_for_pass_tick": 3, "execute_tick": 4}),
        ("recon_geoscan", {"body_id": "moon", "pass_bandwidth_kbps": 1.0, "cells_count": 2, "cells": [
            {"body_id": "moon", "lat_deg": -89.4, "lon_deg": 122.0, "scanned_tick": 1, "noise_sigma": 0.08, "grades": {"water_ice": 0.06},
             "terrain_slope_deg": 6.4, "boulder_hazard": 0.14, "horizon_sun_mask": 0.86, "co2_atm_available": False},
            {"body_id": "moon", "lat_deg": -89.0, "lon_deg": 122.0, "scanned_tick": 1, "noise_sigma": 0.08, "grades": {"water_ice": 0.02},
             "terrain_slope_deg": 3.0, "boulder_hazard": 0.1, "horizon_sun_mask": 0.8}]}),
        ("assay_discovery", {"node_id": "shackleton_rim", "survey_level": 2, "direct_survey": True, "revealed_deposits": {"water_ice": 0.058}}),
        ("flight_playback", {"id": "flt-1", "tick": 1, "company_id": "co-a1b2c3", "assembly_id": "asm-1", "body_id": "earth", "phase": "ascent",
                             "outcome": "success", "diagnostic": "ok", "flight_time_s": 1.0, "events": ["T+0"],
                             "telemetry": [{"t": 0.0, "alt_m": 0.0, "q_pa": 0.0}, {"t": 0.5, "alt_m": 10.0, "q_pa": 5.0, "new_field": 1}],
                             "booster_telemetry": [{"t": 0.0, "alt_m": 0.0}]}),
        ("order_fill", {"id": "trd-1", "tick": 1, "node_id": "llo_depot", "commodity": "lox", "buyer_id": "co-a1b2c3", "seller_id": "co-z", "price": 1.0, "quantity": 2.0}),
        ("event", {"tick": 1, "company_id": "co-a1b2c3", "severity": "warning", "category": "thermal_runaway", "message": "hot"}),
        ("dm_received", {"id": "msg-1", "tick": 1, "sender_id": "co-z", "recipient_id": "co-a1b2c3", "topic": "t", "body": "b"}),
    ]
    ring.advance(1)
    for kind, data in samples:
        await ing.handle(ring.emit(kind, data))
    await ing.handle(ring.packets[0])
    for table, n in [("telemetry_pulses", 1), ("assembly_vitals", 2), ("action_receipts", 1), ("commands_queued", 1), ("geoscans", 1),
                     ("geoscan_cells", 2), ("assay_discoveries", 1), ("flights", 1), ("flight_trace", 3), ("order_fills", 1),
                     ("events", 1), ("dms", 1)]:
        assert count(store, f"SELECT COUNT(*) FROM {table}") == n, table
    assert store.one("SELECT our_side FROM order_fills")["our_side"] == "buy"
    assert json.loads(store.one("SELECT extra_json FROM flight_trace WHERE i=1 AND track='main'")["extra_json"]) == {"new_field": 1}
    beacon = store.one("SELECT * FROM assembly_vitals WHERE assembly_id='asm-002'")
    assert beacon["link_tier"] == "low_rate_beacon" and beacon["health_bucket"] == "nominal" and beacon["health"] is None
    kinds = {r["kind"] for r in store.query("SELECT kind FROM triggers")}
    assert {"failed_receipt", "flight_playback", "event_warning", "dm_received", "geoscan_flush", "assay_discovery"} <= kinds


async def test_reconnect_against_real_ws(tmp_path):
    """Real WebSocket: socket drop -> backoff -> new ticket -> after_seq replay; seq jump -> HTTP backfill."""
    from mission_control.client import GameClient

    srv = FakeServer().start()
    try:
        s = load_settings(db_path=tmp_path / "rt.db", token="sr-test", api_url=srv.url)
        store, bus = Store(s.db_path), Bus()
        client = GameClient(s)
        ing = StreamIngestor(s, store, client, bus, PacketWriter(store), DsnGuard(s, store, client, bus), recv_timeout=5)
        srv.ring.advance(5)
        task = asyncio.create_task(ing.run())

        async def wait_for(cond, timeout=8.0):
            t0 = time.time()
            while time.time() - t0 < timeout:
                if cond():
                    return True
                await asyncio.sleep(0.05)
            return False

        assert await wait_for(lambda: ing.state == "streaming" and ing.last_seq == 5)
        for _ in range(5):
            srv.advance(1)
            await asyncio.sleep(0.05)
        assert await wait_for(lambda: ing.last_seq == 10)
        srv.drop_sockets()
        await asyncio.sleep(0.2)
        srv.advance(3)                      # emitted while we are disconnected
        assert await wait_for(lambda: ing.last_seq == 13 and ing.state == "streaming")
        assert srv.connects[-1] == 10       # reconnected with after_seq = last persisted seq
        srv.skip_live = {15, 16}            # these never go out live -> seq jump -> HTTP backfill
        srv.advance(4)
        assert await wait_for(lambda: ing.last_seq == 17)
        srv.lagged()
        srv.advance(1)
        assert await wait_for(lambda: ing.last_seq == 18)
        assert seqs(store, 7) == list(range(1, 19))
        assert ing.stats["reconnects"] >= 1 and ing.stats["gaps_detected"] >= 2
        assert store.one("SELECT SUM(unrecoverable) AS u FROM stream_gaps")["u"] == 0
        assert srv.dsn_calls == ["telemetry"]  # only the bootstrap snapshot
        ing.stop()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await client.close()
    finally:
        srv.stop()

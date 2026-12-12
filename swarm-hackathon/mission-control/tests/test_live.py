"""Live smoke tests against the practice server (server-impl). Skipped unless reachable.

  uv run pytest -m live -s                       # ~30 s at 1 tick/s, then ~25 s at 10x
Env: SPACERACE_API_URL (default http://localhost:8100), SPACERACE_API_TOKEN or data/token,
     SPACERACE_ADMIN_TOKEN (default admin-dev-token, mock-only) for the speed-up test.
"""

from __future__ import annotations

import asyncio
import os
import time

import httpx
import pytest

from mission_control.config import load_settings
from mission_control.service import Service

URL = os.environ.get("SPACERACE_API_URL", "http://localhost:8100")
ADMIN = os.environ.get("SPACERACE_ADMIN_TOKEN", "admin-dev-token")


def _up() -> bool:
    try:
        return httpx.get(f"{URL}/v1/health", timeout=2).status_code == 200
    except Exception:
        return False


pytestmark = [pytest.mark.live, pytest.mark.skipif(not _up(), reason=f"no practice server at {URL}")]


def _admin(path: str, body: dict | None = None) -> dict:
    r = httpx.post(f"{URL}{path}", json=body or {}, headers={"Authorization": f"Bearer {ADMIN}"}, timeout=5)
    r.raise_for_status()
    return r.json()


async def _run(tmp_path, seconds: float) -> tuple[Service, dict]:
    s = load_settings(db_path=tmp_path / "live.db", api_url=URL)
    assert s.token, "register first: python -m mission_control register <name> (or set SPACERACE_API_TOKEN)"
    svc = Service(s)
    await svc.start()
    t0 = time.time()
    first_tick = None
    while time.time() - t0 < seconds:
        await asyncio.sleep(0.5)
        if first_tick is None and svc.ingestor.last_tick:
            first_tick = svc.ingestor.last_tick
    h = svc.health()
    await svc.stop()
    return svc, {"first_tick": first_tick, **h}


def _assert_contiguous(svc: Service) -> dict:
    ep = svc.ingestor.epoch
    rows = svc.store.query("SELECT seq FROM stream_packets WHERE stream_epoch=? ORDER BY seq", (ep,))
    sq = [r["seq"] for r in rows]
    assert sq, "no packets persisted"
    assert sq == list(range(sq[0], sq[-1] + 1)), "hole in persisted seqs"
    lost = svc.store.one("SELECT COALESCE(SUM(unrecoverable),0) AS u FROM stream_gaps")["u"]
    assert lost == 0
    ticks = svc.store.query("SELECT tick FROM telemetry_pulses WHERE stream_epoch=? ORDER BY seq", (ep,))
    t = [r["tick"] for r in ticks]
    assert t == list(range(t[0], t[-1] + 1)), "missing telemetry_pulse ticks"
    return {"packets": len(sq), "pulses": len(t), "first_tick": t[0], "last_tick": t[-1]}


async def test_live_30s_realtime(tmp_path):
    st = httpx.get(f"{URL}/v1/health").json()
    if st.get("tick_ms", 1000) < 900:
        _admin("/v1/admin/speed", {"tick_ms": 1000})
    svc, h = await _run(tmp_path, 30)
    res = _assert_contiguous(svc)
    print("\nrealtime:", res, "pps", h["ingestor"]["packets_per_sec"], "dsn", h["ingestor"]["dsn"])
    assert res["pulses"] >= 28  # 30 s at 1 tick/s (+ replay of the retained ring)
    assert h["ingestor"]["dsn"]["paid_calls"] == 0
    assert {p["endpoint"] for p in h["polls"] if p["ok_count"] > 0} >= {"health", "whoami", "leaderboard", "macro", "orderbook", "rfps", "comms"}


async def test_live_speedup_10x(tmp_path):
    _admin("/v1/admin/speed", {"sim_speed": 10})
    try:
        svc, h = await _run(tmp_path, 25)
        res = _assert_contiguous(svc)
        print("\n10x:", res, "pps", h["ingestor"]["packets_per_sec"], "lag", h["ingestor"]["seq_lag"])
        assert res["last_tick"] - res["first_tick"] >= 150  # ~10 ticks/s kept up
        assert h["ingestor"]["seq_lag"] is not None and h["ingestor"]["seq_lag"] <= 20
    finally:
        _admin("/v1/admin/speed", {"tick_ms": 1000})
        assert httpx.get(f"{URL}/v1/health").json()["tick_ms"] == 1000

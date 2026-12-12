"""WebSocket stream: tickets, hello frame, after_seq replay, live push, stream_lagged, epoch reset, socket cap."""

from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import ADMIN, step


def _ticket(c, h):
    return c.post("/v1/company/ws-ticket", headers=h).json()["ticket"]


def test_hello_replay_and_live(team):
    c, body, h = team
    step(c, 3)  # 3 telemetry pulses in the ring
    with c.websocket_connect(f"/ws/company/stream?ticket={_ticket(c, h)}&after_seq=0") as ws:
        hello = ws.receive_json()
        assert hello["kind"] == "hello" and "seq" not in hello
        assert hello["company_id"] == body["company_id"] and hello["latest_seq"] == 3
        assert hello["retention_window_ticks"] == 16 and hello["buffer_evicted_before_seq"] is None
        replay = [ws.receive_json() for _ in range(3)]
        assert [p["seq"] for p in replay] == [1, 2, 3]
        assert all(p["kind"] == "telemetry_pulse" for p in replay)
        step(c)
        live = ws.receive_json()
        assert live["seq"] == 4 and live["tick"] == 4


def test_no_after_seq_means_no_replay(team):
    c, _, h = team
    step(c, 2)
    with c.websocket_connect(f"/ws/company/stream?ticket={_ticket(c, h)}") as ws:
        assert ws.receive_json()["kind"] == "hello"
        step(c)
        assert ws.receive_json()["seq"] == 3


def test_ticket_single_use_and_invalid(team):
    c, _, h = team
    t = _ticket(c, h)
    with c.websocket_connect(f"/ws/company/stream?ticket={t}") as ws:
        ws.receive_json()
    with pytest.raises(WebSocketDisconnect) as exc:
        with c.websocket_connect(f"/ws/company/stream?ticket={t}") as ws:
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws/company/stream?ticket=wst-bogus") as ws:
            ws.receive_json()


def test_eviction_gap_reported(team):
    c, _, h = team
    step(c, 20)  # ring keeps 16 ticks
    page = c.get("/v1/company/stream?after_seq=0", headers=h).json()
    assert page["min_available_seq"] == 5 and page["buffer_evicted_before_seq"] == 4
    assert len(page["packets"]) == 16
    with c.websocket_connect(f"/ws/company/stream?ticket={_ticket(c, h)}&after_seq=1") as ws:
        hello = ws.receive_json()
        assert hello["buffer_evicted_before_seq"] == 4 and hello["buffer_evicted_before_tick"] == 4


def test_http_paging_has_more(team):
    c, _, h = team
    step(c, 10)
    p1 = c.get("/v1/company/stream?after_seq=0&limit=4", headers=h).json()
    assert p1["has_more"] is True and [p["seq"] for p in p1["packets"]] == [1, 2, 3, 4]
    p2 = c.get("/v1/company/stream?after_seq=4&limit=1000", headers=h).json()
    assert p2["has_more"] is False and p2["packets"][-1]["seq"] == 10
    assert c.get("/v1/company/stream?after_seq=0&limit=1001", headers=h).status_code == 400


def test_stream_lagged(team, monkeypatch):
    import server_impl.engine.stream as stream_mod
    c, _, h = team
    monkeypatch.setattr(stream_mod, "SUBSCRIBER_QUEUE_MAX", 1)
    with c.websocket_connect(f"/ws/company/stream?ticket={_ticket(c, h)}") as ws:
        assert ws.receive_json()["kind"] == "hello"
        # one tick emits 3 packets for this company at once (2 receipts + pulse) -> queue of 1 overflows
        c.post("/v1/company/actions", headers=h, json={"actions": [
            {"kind": "send_comms", "topic": "a", "body": "x"}, {"kind": "send_comms", "topic": "b", "body": "y"}]})
        step(c)
        frames = [ws.receive_json() for _ in range(2)]
        lag = [f for f in frames if f["kind"] == "stream_lagged"]
        assert lag and lag[0]["skipped"] >= 1 and "hint" in lag[0] and "latest_seq" in lag[0]


def test_epoch_reset(team):
    c, body, h = team
    step(c, 5)
    e1 = c.get("/v1/company/whoami", headers=h).json()["stream_epoch"]
    c.post("/v1/admin/reset", headers=ADMIN)
    c.post("/v1/admin/pause", headers=ADMIN)
    w = c.get("/v1/company/whoami", headers=h).json()   # token survives reset
    assert w["stream_epoch"] == e1 + 1 and w["stream_latest_seq"] <= 1
    with c.websocket_connect(f"/ws/company/stream?ticket={_ticket(c, h)}&after_seq=5") as ws:
        hello = ws.receive_json()
        assert hello["stream_epoch"] == e1 + 1 and hello["latest_seq"] < 5


def test_socket_cap(team, monkeypatch):
    import server_impl.api.routers.stream as srouter
    c, _, h = team
    monkeypatch.setattr(srouter, "MAX_SOCKETS", 1)
    with c.websocket_connect(f"/ws/company/stream?ticket={_ticket(c, h)}") as ws:
        ws.receive_json()
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect(f"/ws/company/stream?ticket={_ticket(c, h)}") as ws2:
                ws2.receive_json()

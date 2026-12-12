"""Live uvicorn server tests: real wall-clock tick rate (1000 ms), admin speed-up, and the hosted MCP
endpoint exercised with the official MCP Python client (initialize, tools/list, tools/call,
resources/list, resources/read, prompts/list)."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn

from server_impl.app.main import create_app
from server_impl.config import Settings

ADMIN = {"Authorization": "Bearer admin-dev-token"}


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    port = _free_port()
    settings = Settings(start_paused=False, bots=False, tick_ms=1000, data_dir=str(tmp_path_factory.mktemp("live")),
                        rate_limit_rps=1000.0, rate_limit_burst=1000.0)
    server = uvicorn.Server(uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/v1/health").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    reg = httpx.post(base + "/v1/register", json={"name": "Live", "passcode": "spacerace"}).json()
    yield base, reg["token"]
    server.should_exit = True
    th.join(timeout=5)


def _intervals(base):
    return httpx.get(base + "/metrics").json()["tick_interval_ms"]


def test_real_time_clock_1000ms(live):
    base, _ = live
    t0 = httpx.get(base + "/v1/health").json()["tick"]
    time.sleep(4.2)
    t1 = httpx.get(base + "/v1/health").json()["tick"]
    assert 3 <= t1 - t0 <= 5, (t0, t1)
    iv = _intervals(base)
    assert iv["count"] >= 2 and abs(iv["mean"] - 1000.0) < 40.0, iv
    assert httpx.get(base + "/v1/health").json()["tick_ms"] == 1000.0


def test_admin_speed_up_and_pause(live):
    base, tok = live
    assert httpx.post(base + "/v1/admin/speed", headers={"Authorization": f"Bearer {tok}"}, json={"tick_ms": 100}).status_code == 403
    r = httpx.post(base + "/v1/admin/speed", headers=ADMIN, json={"sim_speed": 10}).json()
    assert r["tick_ms"] == 100.0
    t0 = httpx.get(base + "/v1/health").json()["tick"]
    time.sleep(2.0)
    t1 = httpx.get(base + "/v1/health").json()["tick"]
    assert 15 <= t1 - t0 <= 25, (t0, t1)
    walls = httpx.get(base + "/metrics").json()["tick_interval_ms"]
    assert walls["p50"] < 150.0, walls
    httpx.post(base + "/v1/admin/pause", headers=ADMIN)
    p0 = httpx.get(base + "/v1/health").json()
    time.sleep(0.5)
    p1 = httpx.get(base + "/v1/health").json()
    assert p0["paused"] and p0["tick"] == p1["tick"]
    httpx.post(base + "/v1/admin/speed", headers=ADMIN, json={"tick_ms": 1000})
    httpx.post(base + "/v1/admin/resume", headers=ADMIN)


def test_websocket_live_ticks(live):
    import websockets
    base, tok = live
    h = {"Authorization": f"Bearer {tok}"}

    async def run():
        t = httpx.post(base + "/v1/company/ws-ticket", headers=h).json()["ticket"]
        url = base.replace("http://", "ws://") + f"/ws/company/stream?ticket={t}"
        async with websockets.connect(url) as ws:
            hello = json.loads(await ws.recv())
            assert hello["kind"] == "hello"
            pkt = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
            assert pkt["kind"] == "telemetry_pulse" and pkt["seq"] > hello["latest_seq"]
        # expired/used ticket is rejected with HTTP 401 at upgrade
        with pytest.raises(Exception) as exc:
            async with websockets.connect(url) as ws:
                await ws.recv()
        assert "401" in str(exc.value)
    asyncio.run(run())


def test_mcp_with_official_client(live):
    import httpx2
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    base, tok = live

    async def run():
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {tok}"}, timeout=30) as hc:
            async with streamable_http_client(base + "/mcp", http_client=hc) as streams:
                read, write = streams[0], streams[1]
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    assert init.server_info.name == "spacerace"
                    tools = (await session.list_tools()).tools
                    names = {t.name for t in tools}
                    assert names == {"read_docs", "get_event_info", "get_catalog", "get_flight_computer_spec",
                                     "get_company_whoami", "get_company_telemetry", "poll_company_stream", "submit_actions",
                                     "run_flight_qualification", "run_autonomy_qualification", "get_orderbook", "get_rfps",
                                     "get_p2p_market", "get_leaderboard"}
                    res = await session.call_tool("get_company_whoami", {})
                    text = res.content[0].text
                    assert json.loads(text)["cash_usd"] == 4_000_000.0
                    res = await session.call_tool("submit_actions", {"actions": [{"kind": "send_comms", "topic": "mcp", "body": "hi"}],
                                                                     "idempotency_key": "mcp-1"})
                    assert json.loads(res.content[0].text)["queued"] == 1
                    resources = (await session.list_resources()).resources
                    uris = {str(r.uri) for r in resources}
                    assert uris == {"spacerace://docs/skill", "spacerace://docs/protocol", "spacerace://docs/actions",
                                    "spacerace://docs/physics", "spacerace://docs/flight-vm", "spacerace://schema/openapi",
                                    "spacerace://schema/actions"}
                    doc = await session.read_resource("spacerace://docs/skill")
                    assert "Ground-Segment" in doc.contents[0].text
                    prompts = (await session.list_prompts()).prompts
                    assert any(p.name == "architect_ground_segment" for p in prompts)
        # unauthenticated MCP is rejected
        async with httpx2.AsyncClient() as hc:
            r = await hc.post(base + "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            assert r.status_code == 401
    asyncio.run(run())

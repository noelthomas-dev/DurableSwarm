"""Shared fixtures: a fake mission-control backed by mission-control's real schema.sql (vendored copy in
fixtures/), a fake team-sample controller (httpx MockTransport), and an Engine wired to the mock provider
(`make_engine`) or to the Agent SDK provider on a fake `claude` CLI (`make_sdk_engine`, see fake_claude.py)."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import httpx
import pytest

from agent_ops.actions import ActionValidator
from agent_ops.config import load_settings
from agent_ops.engine import Engine
from agent_ops.hub import Hub
from agent_ops.mc import MissionControl
from agent_ops.providers.mock import MockProvider
from agent_ops.store import Store

FIX = Path(__file__).parent / "fixtures"


class FakeMC(MissionControl):
    """Implements MissionControl.sql() against an in-memory SQLite DB with mission-control's schema."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.executescript((FIX / "mc_schema.sql").read_text())
        self.db.execute("INSERT INTO stream_cursor(id, stream_epoch, last_seq, updated_at) VALUES(1, 1, 0, 0)")
        self.last_ok = None
        self.last_error = None
        self.base_url = "fake://mc"

    def set_tick(self, tick: int) -> None:
        self.db.execute("INSERT INTO health_snapshots(fetched_at, tick, tick_ms, sim_speed, paused, companies, "
                        "stream_epoch) VALUES(?,?,?,?,?,?,?)", (time.time() + tick, tick, 1000, 1.0, 0, 5, 1))

    def add_macro(self, tick: int, market: str, price: float, p_base: float = 620.0, q_cap: float = 100.0) -> None:
        self.db.execute("INSERT INTO macro_curves(tick, market, unit, p_base, current_price, q_cap, elasticity, "
                        "q_world_last_tick, implied_q_world, saturation) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (tick, market, "u", p_base, price, q_cap, 0.65, 0, (p_base / price - 1) * q_cap / 0.65,
                         (p_base / price - 1) / 0.65))

    def add_rfp(self, rfp_id: str, tick: int, bids: int = 0, ceiling: float = 2_400_000.0) -> None:
        self.db.execute("INSERT INTO rfps(rfp_id, kind, title, issuer, node_id, quantity, ceiling_usd, min_ask_usd, "
                        "bond_pct, opened_tick, bid_deadline_tick, delivery_deadline_tick, status, bid_count) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (rfp_id, "orbital_delivery", f"Deliver payload ({rfp_id})", "Agency", "leo_return", 10.0,
                         ceiling, ceiling * 0.35, 10.0, tick - 5, tick + 40, tick + 200, "open", bids))

    def add_trigger(self, tick: int, kind: str, ref: str = "", severity: str = "info", summary: str = "") -> None:
        self.db.execute("INSERT INTO triggers(tick, created_at, kind, ref, severity, summary) VALUES(?,?,?,?,?,?)",
                        (tick, time.time(), kind, ref, severity, summary))

    async def sql(self, sql: str, params=(), limit: int = 1000):
        cur = self.db.execute(sql, list(params))
        cols = [c[0] for c in cur.description] if cur.description else []
        self.last_ok = time.time()
        return [dict(zip(cols, r)) for r in cur.fetchmany(limit)]

    async def aclose(self):
        pass


class FakeController:
    """team-sample controller contract: POST /v1/plans (202 queued / 400 rejected), GET /v1/plans/<id>."""

    def __init__(self):
        self.plans: dict[str, dict] = {}
        self.posts: list[dict] = []
        self.requests = 0
        self.down = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if self.down:
            raise httpx.ConnectError("controller down")
        if request.method == "POST" and request.url.path == "/v1/plans":
            body = json.loads(request.content)
            self.posts.append(body)
            if not (body.get("approval") or {}).get("approved_by"):
                return httpx.Response(400, json={"ok": False, "error": "plan is not approved"})
            if body["plan_id"] in self.plans:
                return httpx.Response(202, json={"ok": True, "plan_id": body["plan_id"], "duplicate": True})
            self.plans[body["plan_id"]] = {"plan_id": body["plan_id"], "status": "queued", "body": body, "steps": [
                {"step_name": s["step_name"], "status": "waiting", "idempotency_key": None, "attempts": 0,
                 "receipts": []} for s in body["steps"]]}
            return httpx.Response(202, json={"ok": True, "plan_id": body["plan_id"], "status": "queued"})
        if request.method == "GET" and request.url.path.startswith("/v1/plans/"):
            pid = request.url.path.rsplit("/", 1)[1]
            p = self.plans.get(pid)
            return httpx.Response(200, json=p) if p else httpx.Response(404, json={"error": "no plan"})
        return httpx.Response(404, json={"error": "nope"})

    def finish(self, plan_id: str, status: str = "done") -> None:
        p = self.plans[plan_id]
        p["status"] = status
        for s in p["steps"]:
            s["status"] = "ok" if status == "done" else "failed"
            s["idempotency_key"] = f"{p['body']['mission_id']}:{s['step_name']}:{plan_id}"
            s["receipts"] = [{"kind": "send_comms", "ok": status == "done", "summary": "receipt"}]


@pytest.fixture
def validator():
    return ActionValidator.load(None)


@pytest.fixture
def fake_mc():
    mc = FakeMC()
    mc.set_tick(1000)
    return mc


@pytest.fixture
def controller():
    return FakeController()


def _gated(s):
    """Tests start from the gated policy (every plan waits for a human); a test switches on the path it exercises."""
    s.policy.update(autonomous=False, auto_approve=False, coordinator_may_approve=False)
    return s


@pytest.fixture
def make_engine(tmp_path, fake_mc, controller, validator):
    def _make(provider=None, **over):
        s = _gated(load_settings(provider="mock"))
        s.db_path = str(tmp_path / "ops.db")
        s.runtime = False
        s.controller_url = "http://controller.test"
        for k, v in over.items():
            setattr(s, k, v)
        client = httpx.AsyncClient(transport=httpx.MockTransport(controller.handler))
        e = Engine(s, Store(s.db_path), provider or MockProvider(), mc=fake_mc, validator=validator, hub=Hub(),
                   controller_client=client)
        e.tick = 1000
        return e
    return _make


@pytest.fixture
def make_sdk_engine(tmp_path, fake_mc, controller, validator):
    """Engine on provider `agent_sdk`; the real SDK runs against a scripted fake CLI. `e.sdk.sessions` = the sessions."""
    def _make(scripts, *, fake=None, **over):
        from fake_claude import FakeSdk

        from agent_ops.providers.agent_sdk import AgentSdkProvider
        s = _gated(load_settings(provider="agent_sdk"))
        s.db_path = str(tmp_path / "ops.db")
        s.runtime = False
        s.controller_url = "http://controller.test"
        for k, v in over.items():
            setattr(s, k, v)
        sdk = FakeSdk(scripts, **(fake or {}))
        prov = AgentSdkProvider(timeout=60, transport_factory=sdk.transport, workdir=tmp_path / "agent-sdk")
        client = httpx.AsyncClient(transport=httpx.MockTransport(controller.handler))
        e = Engine(s, Store(s.db_path), prov, mc=fake_mc, validator=validator, hub=Hub(), controller_client=client)
        e.tick = 1000
        e.sdk = sdk
        return e
    return _make

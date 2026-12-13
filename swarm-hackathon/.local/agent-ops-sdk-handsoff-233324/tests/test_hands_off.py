"""Hands-off approvals ([policy] hands_off): the system approves coordinator plans inside machine limits; launches,
builds, credit draws and software stay with the launch director and controller. Seams: engine plans + HTTP API."""
import asyncio

import httpx

from agent_ops.app import create_app
from agent_ops.policy import HANDS_OFF_ACTOR

LAUNCH = {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return",
          "launch_azimuth_deg": 45.0}
CANCEL = {"kind": "cancel_market_order", "order_id": "o1"}
COMMS = {"kind": "send_comms", "topic": "agent-ops", "body": "free text"}
REPAIR = {"kind": "repair_assembly", "assembly_id": "asm_starter_lifter_1"}
OWNER = "belongs to the launch director and controller"


def make(e, actions, source="coordinator", **over):
    draft = {"title": "test plan", "rationale": "r", "abort_if": [], "spend_cap_usd": 1000,
             "steps": [{"step_name": "s1", "preconditions": [], "actions": actions}], **over}
    pid = e.create_plan(draft, source=source, run_id=None, card_ids=[])
    assert e.store.plan(pid)["status"] != "invalid", e.store.plan(pid)["validation_error"]
    return pid


async def settle(e):
    await asyncio.gather(*e.tasks)
    await asyncio.sleep(0)


def on(make_engine, **pol):
    e = make_engine()
    e.s.policy.update({"hands_off": True, **pol})
    return e


async def test_auto_coordinator_and_listed_human_plans_run_without_a_person(make_engine, controller):
    e = on(make_engine)
    pids = [make(e, [CANCEL]), make(e, [COMMS]), make(e, [REPAIR], spend_cap_usd=5000)]
    assert [e.store.plan(p)["approval_class"] for p in pids] == ["auto", "coordinator", "human"]
    await settle(e)
    for p in pids:
        plan = e.store.plan(p)
        assert plan["status"] == "executing" and plan["approved_by"] == HANDS_OFF_ACTOR == plan["authorized_by"], plan
    body = controller.posts[-1]
    assert body["approval"]["approved_by"] == "agent-ops hands-off policy (user instruction 23:26 UTC)"
    assert "hands-off" in body["approval"]["reason"] and body["spend_cap_usd"] == 5000
    rec = e.store.q("SELECT * FROM approvals WHERE action='auto_approve' ORDER BY id")
    assert len(rec) == 3 and all(r["actor"] == HANDS_OFF_ACTOR for r in rec) and "usd=5000.00" in rec[-1]["note"]
    notes = e.store.q("SELECT * FROM notes ORDER BY id")
    assert len(notes) == 3 and all(n["to_agent"] == "all" and n["from_agent"] == "agent-ops" for n in notes)
    assert pids[2] in notes[2]["text"] and "APPROVED" in notes[2]["text"]


async def test_launch_credit_and_unlisted_kinds_are_refused_with_the_reason(make_engine, controller):
    e = on(make_engine)
    e.ref["rfp_bond_pct"]["r1"] = 10.0
    refused = {make(e, [LAUNCH]): OWNER, make(e, [{"kind": "draw_credit", "amount": 1000}]): OWNER,
               make(e, [COMMS, LAUNCH]): OWNER,
               make(e, [{"kind": "submit_rfp_bid", "rfp_id": "r1", "ask_payout": 90000}]): "not in hands_off_kinds",
               make(e, [{"kind": "scrap_assembly", "assembly_id": "a"}]): "never",
               make(e, [REPAIR], spend_cap_usd=None): "spend_cap_usd",
               make(e, [REPAIR], downside_usd=-30000): "downside",
               make(e, [REPAIR], spend_cap_usd=30000): "25,000"}
    await settle(e)
    for pid, why in refused.items():
        p = e.store.plan(pid)
        assert p["status"] == "awaiting_approval" and p["approved_by"] is None, p
        assert "hands-off refused" in p["approval_reason"] and why in p["approval_reason"], p["approval_reason"]
    assert controller.posts == [] and e.store.scalar("SELECT COUNT(*) FROM approvals") == 0
    notes = e.store.q("SELECT * FROM notes WHERE to_agent='all'")
    assert len(notes) == len(refused) and all("NOT approved" in n["text"] for n in notes)
    await e.approve_plan(next(iter(refused)), "alice")              # a person can still approve it the old way
    assert controller.posts[-1]["approval"]["approved_by"] == "alice"


async def test_rolling_spend_cap_and_rate_cap(make_engine, controller):
    e = on(make_engine, hands_off_max_usd_per_500_ticks=40000)
    a, b, c = (make(e, [REPAIR], spend_cap_usd=usd) for usd in (20000, 20000, 1000))   # same tick, before any settles
    await settle(e)
    assert [e.store.plan(p)["status"] for p in (a, b, c)] == ["executing", "executing", "awaiting_approval"]
    assert "per 500 ticks" in e.store.plan(c)["approval_reason"]
    assert e.hands_off_status()["usd_last_500_ticks"] == 40000
    e.tick = 1600
    d = make(e, [REPAIR], spend_cap_usd=1000)
    await settle(e)
    assert e.store.plan(d)["status"] == "executing"
    e2 = on(make_engine)
    e2.tick = 5000
    many = [make(e2, [CANCEL], spend_cap_usd=0) for _ in range(7)]
    await settle(e2)
    assert [e2.store.plan(p)["status"] for p in many] == ["executing"] * 6 + ["awaiting_approval"]
    assert "per 100 ticks" in e2.store.plan(many[-1])["approval_reason"]


async def test_kill_switch_over_http_stops_and_restarts_approvals(make_engine, controller):
    e = on(make_engine)
    app = create_app(e.s, engine=e)
    app.state.engine = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://ops") as c:
        st = (await c.get("/api/status")).json()["hands_off"]
        assert st["enabled"] is True and st["max_plan_usd"] == 25000 and "repair_assembly" in st["kinds"]
        r = await c.post("/api/policy/hands_off", json={"enabled": False})
        assert r.status_code == 200 and r.json()["enabled"] is False
        assert (await c.get("/api/status")).json()["hands_off"]["enabled"] is False
        pid = make(e, [REPAIR])
        await settle(e)
        assert e.store.plan(pid)["status"] == "awaiting_approval" and controller.posts == []
        assert (await c.post("/api/policy/hands_off", json={"enabled": True})).json()["enabled"] is True
        pid2 = make(e, [REPAIR])
        await settle(e)
        assert e.store.plan(pid2)["status"] == "executing" and e.store.plan(pid)["status"] == "awaiting_approval"
        assert (await c.post("/api/policy/hands_off", json={})).status_code == 422


async def test_hands_off_false_changes_nothing_and_human_started_plans_keep_the_human_path(make_engine, controller):
    e = make_engine()
    assert e.hands_off is False and e.hands_off_status()["enabled"] is False
    pids = [make(e, [CANCEL]), make(e, [COMMS]), make(e, [REPAIR])]
    await settle(e)
    assert all(e.store.plan(p)["status"] == "awaiting_approval" for p in pids)
    assert controller.posts == [] and e.store.q("SELECT * FROM notes") == []
    assert all("hands-off" not in e.store.plan(p)["approval_reason"] for p in pids)
    e.s.policy["hands_off"] = True
    pid = make(e, [REPAIR], source="card")                    # a plan a person started is theirs to approve
    await settle(e)
    assert e.store.plan(pid)["status"] == "awaiting_approval"
    import pytest
    with pytest.raises(PermissionError):
        await e.approve_plan(pid, HANDS_OFF_ACTOR)               # nobody can type the policy's name


async def test_coordinator_prompt_says_so_only_when_on(make_engine):
    e = make_engine()
    await e.run_coordinator("heartbeat")
    assert "HANDS-OFF" not in e.provider.calls[-1].system
    e.s.policy["hands_off"] = True
    await e.run_coordinator("heartbeat")
    sysp = e.provider.calls[-1].system
    assert "HANDS-OFF" in sysp and "repair_assembly" in sysp and "launch director" in sysp and "25,000" in sysp

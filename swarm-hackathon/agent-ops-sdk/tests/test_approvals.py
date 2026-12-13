"""Approval state machine: card -> plan -> approve -> handoff (controller contract) -> executing -> done/failed;
reject, expire, never-class confirmation, coordinator/auto/standing-order paths."""
import asyncio

import pytest

from agent_ops.models import CardDraft

REFS = {"rfps:rfp_id=rfp-1"}
EV = [{"source": "GET /v1/rfps", "db_ref": "rfps:rfp_id=rfp-1", "value": 0, "observed_tick": 1000}]


def card(e, actions, key="contract:rfp-1:bid", urgency="lt_60_ticks", **est):
    d = CardDraft.model_validate({"category": "contract", "title": "t" * 5, "summary": "s" * 5, "evidence": EV,
                                  "proposed_actions": actions, "urgency": urgency, "dedupe_key": key,
                                  "estimate": {"est_nev_delta_usd": 1e5, "p_success": 0.5, **est}})
    res, cid = e.ingest_card(d, "contracts_scout", "run-1", REFS)
    assert res == "created"
    return cid


LAUNCH = {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return",
          "launch_azimuth_deg": 45.0}


async def test_card_with_actions_approve_handoff_execute_done(make_engine, controller):
    e = make_engine()
    cid = card(e, [LAUNCH])
    out = await e.approve_card(cid, "alice", "go")
    pid = out["plan_id"]
    p = e.store.plan(pid)
    assert p["status"] == "executing" and p["handoff_status"] == "accepted" and p["approved_by"] == "alice"
    assert p["authorized_by"] == "human:alice"
    body = controller.posts[-1]
    assert body["approval"]["approved_by"] == "alice" and body["steps"][0]["actions"] == [LAUNCH]
    # launch step waits for clear weather and confirms by flight_playback
    assert body["steps"][0]["preconditions"] == ["home_weather.clearance == 'clear'"]
    assert body["steps"][0]["confirm"] == {"packet": "flight_playback", "outcome": "success"}
    assert e.store.one("SELECT * FROM approved_plans WHERE plan_id=?", (pid,))["handoff_status"] == "accepted"
    assert e.store.card(cid)["status"] == "executing"
    controller.finish(pid, "done")
    await e.sync_step()
    assert e.store.plan(pid)["status"] == "done"
    assert e.store.plan(pid)["exec"]["steps"][0]["receipts"][0]["ok"] is True
    assert e.store.card(cid)["status"] == "done"
    acts = [a["action"] for a in e.store.q("SELECT action FROM approvals ORDER BY id")]
    assert acts == ["approve", "approve", "handoff", "exec_done"]


async def test_double_approve_and_reject_after_approve_conflict(make_engine):
    e = make_engine()
    cid = card(e, [LAUNCH])
    await e.approve_card(cid, "alice")
    with pytest.raises(ValueError):
        await e.approve_card(cid, "bob")
    with pytest.raises(ValueError):
        e.reject_card(cid, "bob")


async def test_reject_card_and_suppress_repeat(make_engine):
    e = make_engine()
    cid = card(e, [LAUNCH])
    e.reject_card(cid, "bob", "not now")
    assert e.store.card(cid)["status"] == "rejected"
    d = CardDraft.model_validate({"category": "contract", "title": "again", "summary": "again", "evidence": EV,
                                  "dedupe_key": "contract:rfp-1:bid"})
    assert e.ingest_card(d, "contracts_scout", "run-2", REFS)[0] == "suppressed"


async def test_expiry_nothing_executes(make_engine, controller):
    e = make_engine()
    cid = card(e, [], urgency="now")             # ttl 30 ticks
    e._expire(1031)
    assert e.store.card(cid)["status"] == "expired"
    assert controller.posts == []
    with pytest.raises(ValueError):
        await e.approve_card(cid, "alice")


async def test_card_without_actions_asks_coordinator_then_plan_needs_human(make_engine, controller):
    e = make_engine()
    e.s.policy["coordinator_may_approve"] = True          # practice behaviour (match config sets false)
    cid = card(e, [])
    out = await e.approve_card(cid, "carol", "make it so")
    assert out["path"] == "coordinator drafting a plan" and e.store.card(cid)["status"] == "planned"
    assert e._coord_wakes and e._coord_wakes[0]["focus"]["card_id"] == cid
    await e.run_coordinator("test", focus=e._coord_wakes[0]["focus"])
    plan = e.store.q("SELECT * FROM plans")[0]
    assert plan["card_ids"] == [cid]
    # the mock plan is a free-text send_comms -> coordinator class -> coordinator approves it, humans notified
    await asyncio.sleep(0)
    for _ in range(5):
        await asyncio.sleep(0.01)
    p = e.store.plan(plan["plan_id"])
    assert p["approval_class"] == "coordinator" and p["approved_by"] == "coordinator"
    assert p["status"] == "executing"


async def test_never_class_requires_typed_confirmation(make_engine):
    e = make_engine()
    cid = card(e, [{"kind": "scrap_assembly", "assembly_id": "asm_x"}])
    with pytest.raises(PermissionError):
        await e.approve_card(cid, "alice")
    pid = e.store.card(cid)["plan_id"]
    assert e.store.plan(pid)["status"] == "awaiting_approval"
    await e.approve_plan(pid, "alice", confirm="CONFIRM")
    assert e.store.plan(pid)["status"] == "executing"


async def test_reserved_actor_names_and_empty_actor(make_engine):
    e = make_engine()
    cid = card(e, [LAUNCH])
    with pytest.raises(PermissionError):
        await e.approve_card(cid, "  ")
    pid = e.create_plan({"title": "x" * 5, "steps": [{"step_name": "s", "actions": [LAUNCH]}]}, source="t",
                        run_id=None, card_ids=[])
    with pytest.raises(PermissionError):
        await e.approve_plan(pid, "coordinator")


async def test_auto_class_plan_is_handed_off_without_a_human(make_engine, controller):
    e = make_engine()
    e.s.policy["auto_approve"] = True                     # practice behaviour (match config sets false)
    pid = e.create_plan({"title": "cancel stale", "steps": [{"step_name": "cancel", "actions": [
        {"kind": "cancel_market_order", "order_id": "ord-1"}]}]}, source="coordinator", run_id=None, card_ids=[])
    for _ in range(5):
        await asyncio.sleep(0.01)
    p = e.store.plan(pid)
    assert p["approved_by"] == "policy:auto" and p["status"] == "executing"
    assert controller.posts[-1]["approval"]["required"] is False


async def test_autonomous_approves_a_human_class_plan_without_a_human(make_engine, controller):
    e = make_engine()
    e.s.policy["autonomous"] = True
    pid = e.create_plan({"title": "relaunch", "steps": [{"step_name": "go", "actions": [LAUNCH]}]},
                        source="coordinator", run_id=None, card_ids=[])
    for _ in range(5):
        await asyncio.sleep(0.01)
    p = e.store.plan(pid)
    assert p["approval_class"] == "human"
    assert p["approved_by"] == "policy:autonomous" and p["status"] == "executing"
    assert controller.posts[-1]["approval"]["approved_by"] == "policy:autonomous"


async def test_autonomous_still_holds_a_never_class_plan(make_engine, controller):
    e = make_engine()
    e.s.policy["autonomous"] = True
    pid = e.create_plan({"title": "scrap", "steps": [{"step_name": "scrap", "actions": [
        {"kind": "scrap_assembly", "assembly_id": "asm_starter_lifter_1"}]}]},
        source="coordinator", run_id=None, card_ids=[])
    for _ in range(5):
        await asyncio.sleep(0.01)
    p = e.store.plan(pid)
    assert p["approval_class"] == "never"
    assert p["status"] == "awaiting_approval" and not p.get("approved_by") and controller.posts == []


async def test_match_config_auto_class_plan_waits_for_a_human(make_engine, controller):
    e = make_engine()
    assert e.s.policy.get("auto_approve") is False
    pid = e.create_plan({"title": "repay", "steps": [{"step_name": "repay", "actions": [
        {"kind": "repay_credit", "amount": 100000}]}]}, source="coordinator", run_id=None, card_ids=[])
    for _ in range(5):
        await asyncio.sleep(0.01)
    p = e.store.plan(pid)
    assert p["status"] == "awaiting_approval" and not p.get("approved_by")


async def test_standing_order_authorizes_inside_envelope_only(make_engine, controller):
    e = make_engine()
    e.store.insert("standing_orders", {"order_id": "so-1", "name": "relaunch", "enabled": 1,
                                       "allowed_kinds_json": ["launch_transit"],
                                       "param_bounds_json": {"launch_transit": {"launch_azimuth_deg": [40, 50]}},
                                       "max_per_hour": 1, "created_by": "alice", "created_at": 0})
    pid = e.create_plan({"title": "relaunch", "steps": [{"step_name": "go", "actions": [LAUNCH]}]},
                        source="coordinator", run_id=None, card_ids=[])
    for _ in range(5):
        await asyncio.sleep(0.01)
    assert e.store.plan(pid)["approved_by"] == "standing:so-1"
    # rate limit: the second one needs a human
    pid2 = e.create_plan({"title": "relaunch 2", "steps": [{"step_name": "go", "actions": [LAUNCH]}]},
                         source="coordinator", run_id=None, card_ids=[])
    await asyncio.sleep(0.05)
    assert e.store.plan(pid2)["status"] == "awaiting_approval"
    # outside the envelope
    out = dict(LAUNCH, launch_azimuth_deg=80.0)
    e.store.exec("DELETE FROM standing_order_uses")
    pid3 = e.create_plan({"title": "relaunch 3", "steps": [{"step_name": "go", "actions": [out]}]},
                         source="coordinator", run_id=None, card_ids=[])
    await asyncio.sleep(0.05)
    assert e.store.plan(pid3)["status"] == "awaiting_approval"


async def test_controller_down_then_retry(make_engine, controller):
    e = make_engine()
    controller.down = True
    cid = card(e, [LAUNCH])
    out = await e.approve_card(cid, "alice")
    p = e.store.plan(out["plan_id"])
    assert p["status"] == "approved" and p["handoff_status"] == "pending_retry"
    controller.down = False
    e.store.exec("UPDATE plans SET approved_at = approved_at - 10")
    await e.sync_step(retry=True)
    assert e.store.plan(out["plan_id"])["handoff_status"] == "accepted"


async def test_controller_rejection_marks_plan_failed(make_engine, controller):
    e = make_engine()
    cid = card(e, [LAUNCH])
    out = await e.approve_card(cid, "alice")
    controller.finish(out["plan_id"], "failed")
    await e.sync_step()
    assert e.store.plan(out["plan_id"])["status"] == "failed"
    assert e.store.card(cid)["status"] == "failed"


def test_invalid_plan_preconditions_rejected(make_engine):
    e = make_engine()
    pid = e.create_plan({"title": "bad", "steps": [{"step_name": "a", "preconditions": ["os.system('x')"],
                                                     "actions": [LAUNCH]}]}, source="coordinator", run_id=None,
                        card_ids=[])
    p = e.store.plan(pid)
    assert p["status"] == "invalid" and "unsupported expression" in p["validation_error"]
    pid2 = e.create_plan({"title": "bad2", "steps": [{"step_name": "a", "preconditions": ["receipt(b).ok"],
                                                      "actions": [LAUNCH]}]}, source="coordinator", run_id=None,
                         card_ids=[])
    assert "earlier step" in e.store.plan(pid2)["validation_error"]


async def test_idea_becomes_plan_request_and_plan(make_engine):
    e = make_engine()
    idea = e.submit_idea("dana", "Offer our pad as a public utility at Alcantara", "infra")
    c = e.store.card(idea["card_id"])
    assert c["kind"] == "plan_request" and c["source_agent"] == "human:dana"
    w = e._coord_wakes[0]
    assert w["human"] and w["focus"] == {"idea_id": idea["idea_id"]}
    await e.run_coordinator("idea", focus=w["focus"])
    i = e.store.one("SELECT * FROM ideas WHERE idea_id=?", (idea["idea_id"],))
    assert i["status"] == "planned" and i["plan_id"]
    assert idea["card_id"] in e.store.plan(i["plan_id"])["card_ids"]


async def test_bid_card_deadline_clamped_to_rfp_bid_deadline(make_engine, controller):
    e = make_engine()
    e.ref["rfp_bid_deadline"]["rfp-1"] = 1012
    cid = card(e, [{"kind": "submit_rfp_bid", "rfp_id": "rfp-1", "ask_payout": 1000}])   # LLM said 60 ticks
    assert e.store.card(cid)["expires_tick"] == 1012
    e.tick = 1013
    with pytest.raises(ValueError, match="deadline"):
        await e.approve_card(cid, "alice")
    assert controller.posts == []


async def test_finding_without_actions_is_acknowledged_not_planned(make_engine, controller):
    e = make_engine()
    d = CardDraft.model_validate({"kind": "finding", "category": "competitor", "title": "Rival pad is cheaper",
                                  "summary": "FYI", "evidence": EV, "dedupe_key": "competitor:pad:info"})
    _, cid = e.ingest_card(d, "competitor_intel", "run-1", REFS)
    out = await e.approve_card(cid, "bob")
    assert out["path"].startswith("acknowledged") and e.store.card(cid)["status"] == "done"
    assert not e._coord_wakes and controller.posts == []


async def test_match_config_coordinator_never_approves(make_engine, controller):
    """Match config (coordinator_may_approve = false): a coordinator-class plan waits for a human click."""
    e = make_engine()
    assert e.s.policy.get("coordinator_may_approve") is False
    cid = card(e, [])
    await e.approve_card(cid, "carol", "make it so")
    await e.run_coordinator("test", focus=e._coord_wakes[0]["focus"])
    for _ in range(5):
        await asyncio.sleep(0.01)
    p = e.store.q("SELECT * FROM plans")[0]
    assert p["approved_by"] is None and p["status"] != "executing"
    assert controller.posts == []

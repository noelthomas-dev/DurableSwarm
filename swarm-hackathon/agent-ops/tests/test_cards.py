"""Card validation, evidence rule, action schema, approval class (spec s10 checks 1-3)."""
import json

import pytest
from pydantic import ValidationError

from agent_ops.models import CardDraft, MonitorOutput, extract_json
from agent_ops.policy import classify
from agent_ops.providers.mock import MockProvider

EV = [{"source": "GET /v1/rfps", "db_ref": "rfps:rfp_id=rfp-1", "field": "bid_count", "value": 0, "observed_tick": 1000}]


def draft(**over):
    d = {"kind": "opportunity", "category": "contract", "title": "Bid on rfp-1", "summary": "Zero bids so far.",
         "evidence": EV, "proposed_actions": [], "estimate": {"est_nev_delta_usd": 100000, "p_success": 0.5},
         "urgency": "lt_60_ticks", "dedupe_key": "contract:rfp-1:bid"}
    d.update(over)
    return CardDraft.model_validate(d)


def test_lenient_parsing_of_llm_quirks():
    c = draft(urgency="URGENT", category="RFPs", confidence="80",
              estimate={"est_nev_delta_usd": "$1.8M", "p_success": 80, "downside_usd": 450000})
    assert c.urgency == "now" and c.category == "contract"
    assert c.confidence == 0.8 and c.estimate.p_success == 0.8
    assert c.estimate.est_nev_delta_usd == 1_800_000 and c.estimate.downside_usd == -450000


def test_card_without_evidence_is_rejected():
    with pytest.raises(ValidationError):
        draft(evidence=[])
    with pytest.raises(ValidationError):
        draft(category="astrology")


def test_extract_json_handles_fences_and_prose():
    assert extract_json('```json\n{"cards": []}\n```') == {"cards": []}
    assert extract_json('Sure! Here it is: {"cards": [{"a": "}"}]} trailing') == {"cards": [{"a": "}"}]}
    with pytest.raises(ValueError):
        extract_json("no json here")


async def test_unknown_action_field_is_stored_invalid_not_forwarded(make_engine, controller):
    e = make_engine()
    bad = draft(proposed_actions=[{"kind": "submit_rfp_bid", "rfp_id": "rfp-1", "ask_payout": 1, "bogus": 2}])
    res, cid = e.ingest_card(bad, "contracts_scout", "run-x", {"rfps:rfp_id=rfp-1"})
    assert res == "invalid"
    c = e.store.card(cid)
    assert c["status"] == "invalid" and "bogus" in c["validation_error"]
    with pytest.raises(ValueError):
        await e.approve_card(cid, "alice")
    assert controller.posts == []


def test_evidence_must_cite_an_input_row(make_engine):
    e = make_engine()
    bad = draft(evidence=[{"source": "x", "db_ref": "made_up_table:id=1"}])
    res, cid = e.ingest_card(bad, "contracts_scout", "run-x", {"rfps:rfp_id=rfp-1"})
    assert res == "invalid" and "evidence" in e.store.card(cid)["validation_error"]


def test_launch_transit_is_always_human(make_engine):
    e = make_engine()
    act = {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return",
           "launch_azimuth_deg": 45.0}
    # the LLM claims it is auto-approvable; the service ignores that
    raw = draft(category="flight_ops", proposed_actions=[act], dedupe_key="flight:launch:now").model_dump()
    raw["approval_class"] = "auto"
    d = CardDraft.model_validate(raw)
    res, cid = e.ingest_card(d, "flight_ops_watcher", "run-y", {"rfps:rfp_id=rfp-1"})
    assert res == "created"
    assert e.store.card(cid)["approval_class"] == "human"
    assert classify([act, {"kind": "cancel_market_order", "order_id": "o1"}], {}, e.s.policy)[0] == "human"


def test_policy_classes(make_engine):
    pol = make_engine().s.policy
    assert classify([{"kind": "cancel_market_order", "order_id": "o"}], {}, pol)[0] == "auto"
    assert classify([{"kind": "send_comms", "topic": "t", "body": "[ack] hi"}], {}, pol)[0] == "auto"
    assert classify([{"kind": "send_comms", "topic": "t", "body": "hi"}], {}, pol)[0] == "coordinator"
    assert classify([{"kind": "scrap_assembly", "assembly_id": "a"}], {}, pol)[0] == "never"
    assert classify([{"kind": "launch_transit", "assembly_id": "a", "weather_override": True}], {}, pol)[0] == "never"
    assert classify([{"kind": "draw_credit", "amount": 1}], {}, pol)[0] == "human"
    ref = {"rfp_bond_pct": {"r1": 10.0}}
    # match config: rfp_bond_coordinator_max_usd = 0 -> even a small-bond bid needs a human (the controller owns bids)
    assert classify([{"kind": "submit_rfp_bid", "rfp_id": "r1", "ask_payout": 90000}], {}, pol, ref)[0] == "human"
    assert classify([{"kind": "submit_rfp_bid", "rfp_id": "r1", "ask_payout": 90000}], {},
                    {**pol, "rfp_bond_coordinator_max_usd": 10000}, ref)[0] == "coordinator"
    assert classify([{"kind": "submit_rfp_bid", "rfp_id": "r1", "ask_payout": 2_000_000}], {}, pol, ref)[0] == "human"
    # big downside forces human even for an auto action
    assert classify([{"kind": "cancel_market_order", "order_id": "o"}], {"downside_usd": -600000}, pol)[0] == "human"


async def test_price_drop_produces_exactly_one_market_card(make_engine, fake_mc):
    """Spec s10 check 1: synthetic macro price drop -> exactly one market_analyst card (dedupe works)."""
    for t, price in ((960, 620.0), (1000, 520.0)):
        fake_mc.add_macro(t, "orbital_compute", price)
        fake_mc.add_macro(t, "beamed_energy", 480.0, p_base=480.0)
    e = make_engine()
    await e.run_monitor("market_analyst", "trigger", [{"kind": "price_move"}])
    fake_mc.set_tick(1025)
    e.tick = 1025
    fake_mc.add_macro(1025, "orbital_compute", 515.0)
    fake_mc.add_macro(1025, "beamed_energy", 480.0, p_base=480.0)
    await e.run_monitor("market_analyst", "heartbeat", [])
    cards = e.store.q("SELECT * FROM cards WHERE source_agent='market_analyst'")
    assert len(cards) == 1
    c = cards[0]
    assert c["dedupe_key"] == "market:orbital_compute:price_drop" and c["version"] == 2
    assert len(c["supersedes"]) == 1 and c["status"] == "new"
    runs = e.store.q("SELECT status FROM runs WHERE agent='market_analyst'")
    assert [r["status"] for r in runs] == ["ok", "ok"]


async def test_invalid_output_gets_one_repair(make_engine):
    good = json.dumps({"cards": []})
    e = make_engine(MockProvider(script={"competitor_intel": ["not json at all", good]}))
    rid = await e.run_monitor("competitor_intel", "heartbeat", [])
    run = e.store.one("SELECT * FROM runs WHERE run_id=?", (rid,))
    assert run["status"] == "ok" and run["repaired"] == 1
    assert e.store.scalar("SELECT COUNT(*) FROM llm_calls WHERE run_id=?", (rid,)) == 2

    e2 = make_engine(MockProvider(script={"competitor_intel": ["nope", '{"cards": [{"title": 1}]}']}))
    rid2 = await e2.run_monitor("competitor_intel", "heartbeat", [])
    run2 = e2.store.one("SELECT * FROM runs WHERE run_id=?", (rid2,))
    assert run2["status"] == "invalid" and run2["repaired"] == 1


def test_monitor_output_caps_cards():
    with pytest.raises(ValidationError):
        MonitorOutput.model_validate({"cards": [draft().model_dump()] * 7})


async def test_semantic_error_triggers_the_single_repair(make_engine, fake_mc, monkeypatch):
    """A card whose action breaks the server schema gets one repair round with the validator's error message."""
    from agent_ops import prompts
    monkeypatch.setitem(prompts.ROLE_ACTION_KINDS, "contracts_scout", ["submit_rfp_bid"])
    fake_mc.add_rfp("rfp-7", 1000)
    bad = {"cards": [{"category": "contract", "title": "Bid rfp-7", "summary": "zero bids",
                      "evidence": [{"source": "GET /v1/rfps", "db_ref": "rfps:rfp_id=rfp-7"}],
                      "proposed_actions": [{"kind": "submit_rfp_bid", "rfp_id": "rfp-7", "ask": 5}],
                      "dedupe_key": "contract:rfp-7:bid"}]}
    good = json.loads(json.dumps(bad))
    good["cards"][0]["proposed_actions"] = [{"kind": "submit_rfp_bid", "rfp_id": "rfp-7", "ask_payout": 5}]
    prov = MockProvider(script={"contracts_scout": [json.dumps(bad), json.dumps(good)]})
    e = make_engine(prov)
    rid = await e.run_monitor("contracts_scout", "heartbeat", [])
    run = e.store.one("SELECT * FROM runs WHERE run_id=?", (rid,))
    assert run["status"] == "ok" and run["repaired"] == 1
    assert "ask" in prov.calls[1].history[1]["content"]          # the repair prompt carries the schema error
    c = e.store.q("SELECT * FROM cards WHERE source_agent='contracts_scout'")[0]
    assert c["status"] == "new" and c["proposed_actions"][0]["ask_payout"] == 5

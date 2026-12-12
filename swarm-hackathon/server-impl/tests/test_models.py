"""Contract tests for server_impl.models (actions, packets, requests, responses)."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from server_impl.models import (
    ACTION_DOMAINS,
    ACTION_KINDS,
    ACTION_MODEL_BY_KIND,
    Action,
    ActionBatch,
    AutonomyStandRequest,
    FlightStandRequest,
    HelloFrame,
    PACKET_DATA_MODELS,
    PACKET_KINDS,
    StreamLaggedFrame,
    TypedStreamPacket,
    example_for,
)
from server_impl.models import packets, requests, responses, subschemas

_action = TypeAdapter(Action)


def test_48_kinds_7_domains():
    assert len(ACTION_KINDS) == 48
    assert len(set(ACTION_KINDS)) == 48
    assert set(ACTION_DOMAINS) == set(ACTION_KINDS)
    counts = {}
    for d in ACTION_DOMAINS.values():
        counts[d] = counts.get(d, 0) + 1
    assert counts == {"vehicle": 3, "software": 6, "spaceports": 4, "manufacturing": 10,
                      "astrogation": 4, "markets": 6, "p2p": 15}


@pytest.mark.parametrize("kind", ACTION_KINDS)
def test_every_example_validates(kind):
    ex = example_for(kind)
    batch = ActionBatch.model_validate({"idempotency_key": f"t-{kind}", "actions": [ex]})
    assert batch.actions[0].kind == kind
    assert isinstance(batch.actions[0], ACTION_MODEL_BY_KIND[kind])


@pytest.mark.parametrize("kind", ACTION_KINDS)
def test_unknown_field_rejects(kind):
    ex = example_for(kind)
    ex["bogus_field"] = 1
    with pytest.raises(ValidationError):
        ActionBatch.model_validate({"actions": [ex]})


def test_unknown_field_in_nested_rejects():
    ex = example_for("design_parametric_vehicle")
    ex["stages"][0]["extra"] = True
    with pytest.raises(ValidationError):
        _action.validate_python(ex)
    ex = example_for("propose_p2p_contract")
    ex["terms"] = dict(ex["terms"], foo=1)
    with pytest.raises(ValidationError):
        _action.validate_python(ex)


def test_unknown_field_rejects_whole_batch():
    good = example_for("spot_trade")
    bad = dict(example_for("send_comms"), extra=1)
    with pytest.raises(ValidationError):
        ActionBatch.model_validate({"actions": [good, bad]})


def test_unknown_kind_rejects():
    with pytest.raises(ValidationError):
        _action.validate_python({"kind": "warp_drive", "assembly_id": "x"})


def test_batch_size_limits():
    ex = example_for("spot_trade")
    ActionBatch.model_validate({"actions": [ex] * 64})
    with pytest.raises(ValidationError):
        ActionBatch.model_validate({"actions": [ex] * 65})
    with pytest.raises(ValidationError):
        ActionBatch.model_validate({"actions": []})
    with pytest.raises(ValidationError):
        ActionBatch.model_validate({"actions": [ex], "extra": 1})


def test_spot_trade_limits():
    base = {"kind": "spot_trade", "node_id": "earth", "commodity": "lox"}
    _action.validate_python(dict(base, delta_tonnes=500.0))
    _action.validate_python(dict(base, delta_tonnes=-500.0))
    for bad in (501.0, -500.5, 0.0):
        with pytest.raises(ValidationError):
            _action.validate_python(dict(base, delta_tonnes=bad))
    with pytest.raises(ValidationError):
        _action.validate_python(dict(base, delta_tonnes=1.0, commodity="unobtainium"))


def test_market_order_limits():
    ex = example_for("post_market_order")
    for k, v in (("quantity", 500.1), ("ttl_ticks", 0), ("ttl_ticks", 1001), ("side", "hold")):
        with pytest.raises(ValidationError):
            _action.validate_python(dict(ex, **{k: v}))


def test_consortium_share_sum():
    ex = example_for("propose_consortium")
    _action.validate_python(ex)
    ex["legs"][0]["share_bps"] = 4000
    with pytest.raises(ValidationError):
        _action.validate_python(ex)


def test_launch_transit_forms():
    _action.validate_python({"kind": "launch_transit", "assembly_id": "a", "destination_node": "leo_return",
                             "launch_azimuth_deg": 45.0})
    _action.validate_python({"kind": "launch_transit", "assembly_id": "a", "target_body": "moon",
                             "target_lat_deg": -89.0, "target_lon_deg": 0.0, "tof_hours": 72.0})
    for bad in (
        {"kind": "launch_transit", "assembly_id": "a"},
        {"kind": "launch_transit", "assembly_id": "a", "target_body": "moon", "target_lat_deg": 1.0},
        {"kind": "launch_transit", "assembly_id": "a", "destination_node": "x", "target_body": "moon",
         "target_lat_deg": 1.0, "target_lon_deg": 1.0},
        {"kind": "launch_transit", "assembly_id": "a", "destination_node": "x", "tof_hours": 0.5},
        {"kind": "launch_transit", "assembly_id": "a", "destination_node": "x", "entry_fpa_deg": 0.0},
        {"kind": "launch_transit", "assembly_id": "a", "target_body": "moon", "target_lat_deg": 90.0,
         "target_lon_deg": 0.0},
    ):
        with pytest.raises(ValidationError):
            _action.validate_python(bad)


def test_misc_ranges():
    with pytest.raises(ValidationError):
        _action.validate_python({"kind": "set_policy", "assembly_id": "a", "duty_cycle": 1.6})
    with pytest.raises(ValidationError):
        _action.validate_python({"kind": "set_policy", "assembly_id": "a", "priority": 6})
    with pytest.raises(ValidationError):
        _action.validate_python(dict(example_for("scan_surface_swathe"), radius_deg=1.0))
    with pytest.raises(ValidationError):
        _action.validate_python(dict(example_for("build_assembly"), label="x" * 65))
    with pytest.raises(ValidationError):
        _action.validate_python(dict(example_for("upload_flight_software"), source="#" * 24577))
    _action.validate_python(dict(example_for("upload_flight_software"), source="#" * 24576))
    with pytest.raises(ValidationError):
        _action.validate_python({"kind": "submit_rfp_bid", "rfp_id": "r", "ask_payout": 0})


def test_set_trusted_peers_no_required_fields():
    _action.validate_python({"kind": "set_trusted_peers"})


def test_flight_stand_aliases():
    r = FlightStandRequest.model_validate({"blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent",
                                           "program_source": "def step(telem, mem):\n    return {}",
                                           "booster_source": "x", "seed": 7, "body_id": "moon"})
    assert r.script and r.booster_script == "x" and r.dispersion_seed == 7 and r.body_node_id == "moon"
    for alias in ("node_id", "target_node", "body_node_id"):
        assert FlightStandRequest.model_validate({"blueprint_id": "b", "phase": "ascent", alias: "mars_jezero"}).body_node_id == "mars_jezero"
    assert FlightStandRequest.model_validate({"blueprint_id": "b", "phase": "ascent"}).body_node_id == "earth"
    assert FlightStandRequest.model_validate({"blueprint_id": "b", "phase": "ascent", "payload_mass_t": 9000}).effective_payload_t == 5000.0
    with pytest.raises(ValidationError):
        FlightStandRequest.model_validate({"blueprint_id": "b", "phase": "ascent", "unknown": 1})
    with pytest.raises(ValidationError):
        FlightStandRequest.model_validate({"blueprint_id": "b", "phase": "ascent", "payload_mass_t": 10001})
    with pytest.raises(ValidationError):
        FlightStandRequest.model_validate({"blueprint_id": "b", "phase": "landing"})


def test_autonomy_stand_aliases_and_clamp():
    for alias in ("code", "script", "source", "program_source"):
        r = AutonomyStandRequest.model_validate({alias: "def step_site(telem, mem):\n    return {}"})
        assert r.code and r.scenario == "lunar_night" and r.ticks == 72 and r.seed == 42
    assert AutonomyStandRequest.model_validate({"code": "x", "ticks": 400}).ticks == 72
    assert AutonomyStandRequest.model_validate({"code": "x", "scenario": "nope"}).scenario == "nope"
    with pytest.raises(ValidationError):
        AutonomyStandRequest.model_validate({"code": "x", "ticks": 0})
    with pytest.raises(ValidationError):
        AutonomyStandRequest.model_validate({"code": "x", "bogus": 0})


def test_packet_examples_validate():
    assert set(PACKET_KINDS) == set(PACKET_DATA_MODELS) and len(PACKET_KINDS) == 9
    ta = TypeAdapter(TypedStreamPacket)
    for kind, model in PACKET_DATA_MODELS.items():
        ex = model.model_config["json_schema_extra"]["examples"][0]
        model.model_validate(ex)
        pkt = ta.validate_python({"seq": 1, "tick": 2, "kind": kind, "data": ex})
        assert pkt.kind == kind
    HelloFrame.model_validate(HelloFrame.model_config["json_schema_extra"]["examples"][0])
    StreamLaggedFrame.model_validate(StreamLaggedFrame.model_config["json_schema_extra"]["examples"][0])


def _models_in(mod):
    return [v for v in vars(mod).values()
            if isinstance(v, type) and issubclass(v, BaseModel) and v.__module__ == mod.__name__]


@pytest.mark.parametrize("mod", [subschemas, packets, requests, responses])
def test_all_models_have_schema_and_examples_validate(mod):
    for m in _models_in(mod):
        m.model_json_schema()
        extra = m.model_config.get("json_schema_extra") or {}
        for ex in (extra.get("examples") or []) if isinstance(extra, dict) else []:
            m.model_validate(ex)


def test_action_union_json_schema():
    schema = _action.json_schema()
    assert len(schema["oneOf"]) == 48
    ActionBatch.model_json_schema()

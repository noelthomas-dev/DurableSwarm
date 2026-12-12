"""End-to-end: quickstart fuel -> upload -> bind -> launch_transit to leo_return via the tick engine,
plus HTTP contract tests for the metered HITL stands (fees, quotas, refunds)."""

from __future__ import annotations

from pathlib import Path

from conftest import packets, receipts, step

SCRIPTS = Path(__file__).resolve().parents[1] / "server_impl" / "data" / "example_scripts"
GOOD = (SCRIPTS / "ascent_leo.py").read_text()
BAD = (SCRIPTS / "ascent_bad.py").read_text()
BOOSTER = (SCRIPTS / "booster_asds.py").read_text()
FDIR = (SCRIPTS / "site_fdir.py").read_text()

FUEL = [
    {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 415.0},
    {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": 91.0},
    {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 16.0},
    {"kind": "refuel_assembly", "assembly_id": "asm_starter_lifter_1", "lox_tonnes": 414.1, "lch4_tonnes": 90.2, "lh2_tonnes": 15.8},
]


def _clear_weather(c):
    """Force clear weather at the home port so the launch is not scrubbed (weather is tested elsewhere)."""
    w = c.app.state.world
    orig = w.refresh_weather

    def patched():
        orig()
        w.weather["earth_cape_canaveral"]["clearance"] = "clear"
    w.refresh_weather = patched


def test_quickstart_launch_reaches_leo_return(team):
    c, body, h = team
    _clear_weather(c)
    c.post("/v1/company/actions", headers=h, json={"idempotency_key": "boot-01", "actions": FUEL})
    c.post("/v1/company/actions", headers=h, json={"idempotency_key": "boot-02", "actions": [
        {"kind": "upload_flight_software", "name": "ascent_v1", "phase": "ascent", "source": GOOD},
        {"kind": "upload_flight_software", "name": "booster_v1", "phase": "booster_landing", "source": BOOSTER},
        {"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "ascent", "program_id": "ascent_v1"},
        {"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "booster_landing", "program_id": "booster_v1"},
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": 45.0},
    ]})
    step(c)
    rs = receipts(c, h)
    assert all(r["ok"] for r in rs), [r["summary"] for r in rs if not r["ok"]]
    launch = [r for r in rs if r["kind"] == "launch_transit"][0]
    assert launch["created_id"].startswith("tr-") and "azimuth 45.0" in launch["summary"]
    fp = [p["data"] for p in packets(c, h) if p["kind"] == "flight_playback"][0]
    assert fp["outcome"] == "success" and fp["phase"] == "ascent"
    assert fp["achieved_periapsis_m"] >= 145_000 and fp["achieved_apoapsis_m"] < 4 * 400_000
    for k in ("id", "tick", "company_id", "assembly_id", "from_node", "to_node", "diagnostic", "flight_time_s", "peak_q_pa",
              "peak_mach", "peak_g_load", "delta_v_expended_ms", "propellant_used_t", "events", "telemetry", "booster_telemetry"):
        assert k in fp
    assert fp["booster_recovered"] is True
    step(c)  # arrival at the next tick
    w = c.get("/v1/company/whoami", headers=h).json()
    assert w["reached_orbit"] is True
    snap = c.get("/v1/company/state", headers=h).json()
    asm = [a for a in snap["assemblies"] if a["assembly_id"] == "asm_starter_lifter_1"][0]
    assert asm["node_id"] == "leo_return" and asm["in_transit"] is False and asm["stage_idx"] == 1
    assert snap["recovered_boosters"] == {"earth_cape_canaveral": ["bp_starter_lifter_mk1"]}
    cats = [p["data"]["category"] for p in packets(c, h) if p["kind"] == "event"]
    assert "first_orbit" in cats and "booster_recovered" in cats and "arrived" in cats


def test_bad_script_launch_loses_vehicle(team):
    c, _, h = team
    _clear_weather(c)
    c.post("/v1/company/actions", headers=h, json={"actions": FUEL + [
        {"kind": "upload_flight_software", "name": "bad", "phase": "ascent", "source": BAD},
        {"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "ascent", "program_id": "bad"},
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": 45.0}]})
    step(c)
    launch = [r for r in receipts(c, h) if r["kind"] == "launch_transit"][0]
    assert launch["ok"] is False and "ascent failed" in launch["summary"]
    fp = [p["data"] for p in packets(c, h) if p["kind"] == "flight_playback"][0]
    assert fp["outcome"] != "success"
    assert c.get("/v1/company/whoami", headers=h).json()["reached_orbit"] is False


def test_launch_rules(team):
    c, _, h = team
    w = c.app.state.world
    c.post("/v1/company/actions", headers=h, json={"actions": FUEL + [
        {"kind": "upload_flight_software", "name": "ascent_v1", "phase": "ascent", "source": GOOD},
        {"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "ascent", "program_id": "ascent_v1"},
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": 150.0},
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "llo_depot", "launch_azimuth_deg": 45.0}]})
    step(c)
    rs = [r for r in receipts(c, h) if r["kind"] == "launch_transit"]
    assert not rs[0]["ok"] and "corridor" in rs[0]["summary"]
    assert not rs[1]["ok"] and "Earth orbital shell" in rs[1]["summary"]
    # weather scrub holds on the pad
    orig = w.refresh_weather

    def scrub():
        orig()
        w.weather["earth_cape_canaveral"]["clearance"] = "scrub"
    w.refresh_weather = scrub
    c.post("/v1/company/actions", headers=h, json={"actions": [
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": 45.0}]})
    step(c)
    last = [r for r in receipts(c, h) if r["kind"] == "launch_transit"][-1]
    assert not last["ok"] and "scrub" in last["summary"]


def test_flight_stand_good_bad_and_fees(team):
    c, _, h = team
    r = c.post("/v1/company/test-stand/flight", headers=h, json={
        "blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent", "launch_azimuth_deg": 45.0, "script": GOOD})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["outcome"] == "orbit_achieved" and b["fee_charged_usd"] == 2000.0
    assert b["achieved_periapsis_m"] >= 145_000 and "peak_q_pa" in b
    bad = c.post("/v1/company/test-stand/flight", headers=h, json={
        "blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent", "launch_azimuth_deg": 45.0, "program_source": BAD}).json()
    assert bad["outcome"] != "orbit_achieved" and bad["fee_charged_usd"] == 2000.0
    assert c.get("/v1/company/whoami", headers=h).json()["cash_usd"] == 4_000_000 - 4000


def test_flight_stand_free_failures(team):
    c, _, h = team
    base = {"blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent", "launch_azimuth_deg": 45.0}
    r = c.post("/v1/company/test-stand/flight", headers=h, json=dict(base, script="def step(telem, mem):\n    return x is None\n"))
    assert r.status_code == 400 and r.json()["error"] == "compile_error" and r.json()["line"] == 2
    r = c.post("/v1/company/test-stand/flight", headers=h, json=dict(base, program_id="gnc-9999"))
    assert r.status_code == 400 and r.json()["error"] == "unknown_program"
    r = c.post("/v1/company/test-stand/flight", headers=h, json={"blueprint_id": "bp_starter_lifter_mk1", "phase": "booster_landing"})
    assert r.status_code == 400 and r.json()["error"] == "missing_program"
    r = c.post("/v1/company/test-stand/flight", headers=h, json=dict(base, launch_azimuth_deg=200.0, script=GOOD))
    assert r.status_code == 400 and r.json()["error"] == "bad_request"
    r = c.post("/v1/company/test-stand/flight", headers=h, json=dict(base, script=GOOD, surprise=1))
    assert r.status_code == 400
    assert c.get("/v1/company/whoami", headers=h).json()["cash_usd"] == 4_000_000.0
    assert len(c.app.state.world.companies[c.get("/v1/company/whoami", headers=h).json()["company_id"]].hitl_runs) == 0


def test_booster_landing_standalone(team):
    c, _, h = team
    r = c.post("/v1/company/test-stand/flight", headers=h, json={
        "blueprint_id": "bp_starter_lifter_mk1", "phase": "booster_landing", "booster_script": BOOSTER}).json()
    assert r["fee_charged_usd"] == 2000.0 and "outcome" in r


def test_autonomy_stand(team):
    c, _, h = team
    r = c.post("/v1/company/test-stand/autonomy", headers=h, json={"scenario": "lunar_night", "ticks": 72, "code": FDIR})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["scenario"] == "lunar_night" and b["outcome"] == "survived" and b["ticks_run"] == 72
    assert b["fee_charged_usd"] == 750.0 and b["min_health"] >= 0.8
    clamp = c.post("/v1/company/test-stand/autonomy", headers=h, json={"scenario": "cme_storm", "ticks": 400, "script": FDIR}).json()
    assert clamp["ticks_run"] == 72
    assert c.post("/v1/company/test-stand/autonomy", headers=h, json={"scenario": "volcano", "code": FDIR}).status_code == 400
    assert c.post("/v1/company/test-stand/autonomy", headers=h, json={"code": "def step_site(t, m):\n  try:\n    pass\n  except:\n    pass\n"}).status_code == 400


def test_hitl_quota_and_402(team):
    c, body, h = team
    w = c.app.state.world
    co = w.companies[body["company_id"]]
    for _ in range(16):
        co.hitl_runs.append(w.tick)
    r = c.post("/v1/company/test-stand/autonomy", headers=h, json={"code": FDIR})
    assert r.status_code == 429 and r.json()["retry_after_ticks"] >= 1
    co.hitl_runs.clear()
    co.hitl_inflight = 2
    r = c.post("/v1/company/test-stand/autonomy", headers=h, json={"code": FDIR})
    assert r.status_code == 429 and r.json()["error"] == "hitl_concurrency"
    co.hitl_inflight = 0
    co.cash = 100.0
    r = c.post("/v1/company/test-stand/flight", headers=h, json={"blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent", "script": GOOD})
    assert r.status_code == 402


def test_unfuelled_launch_holds_on_pad(team):
    c, _, h = team
    _clear_weather(c)
    c.post("/v1/company/actions", headers=h, json={"actions": [
        {"kind": "upload_flight_software", "name": "ascent_v1", "phase": "ascent", "source": GOOD},
        {"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "ascent", "program_id": "ascent_v1"},
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": 45.0}]})
    step(c)
    launch = [r for r in receipts(c, h) if r["kind"] == "launch_transit"][0]
    assert launch["ok"] is False and "tanks are empty" in launch["summary"]
    snap = c.get("/v1/company/state", headers=h).json()
    assert any(a["assembly_id"] == "asm_starter_lifter_1" and a["node_id"] == "earth_cape_canaveral" for a in snap["assemblies"])

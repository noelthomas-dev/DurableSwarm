import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import flight_engineer as fe  # noqa: E402

GOOD = "import math\n\n\ndef step_site(telem, mem):\n    t = telem.get(\"bus_temp_k\", 300.0)\n    return {\"duty_cycle\": 0.0}\n"


@pytest.fixture
def ws(tmp_path, monkeypatch):
    if not (fe.src_team() / "sim" / "site_twin.py").is_file():
        pytest.skip("team-sample sources not mounted")
    monkeypatch.setenv("FE_ROOT", str(tmp_path))
    return fe.Workspace.create("t1")


def test_vm_check_rejects_docstring_and_banned_grammar():
    assert fe.vm_check(GOOD, "step_site") == []
    assert any("docstring" in e for e in fe.vm_check('"""doc"""\n' + GOOD, "step_site"))
    assert any("triple" in e for e in fe.vm_check(GOOD.replace("    t =", "    '''x'''\n    t ="), "step_site"))
    for bad in ("    if t is None:\n        t = 1\n", "    f = lambda x: x\n", "    try:\n        t = 1\n    except Exception:\n        t = 2\n",
                "    t //= 2\n", "    del t\n", "    assert t\n", "    xs = [i for i in range(3)]\n", "    print(t)\n",
                "    import os\n", "    global t\n"):
        src = GOOD.replace("    return", bad + "    return")
        assert fe.vm_check(src, "step_site"), bad
    assert any("entry point" in e for e in fe.vm_check(GOOD, "step"))


def _rep(name, **vals):
    better = {"health": "higher", "hot": "lower"}
    return {"program": name, "metrics": {k: {"value": v, "better": better[k], "tol": 0.0} for k, v in vals.items()}}


def test_comparator_verdicts():
    base = _rep("b", health=0.9, hot=3)
    assert fe.compare_reports(base, _rep("c", health=0.95, hot=3))["verdict"] == "better"
    assert fe.compare_reports(base, _rep("c", health=0.9, hot=3))["verdict"] == "equal"
    mixed = fe.compare_reports(base, _rep("c", health=0.99, hot=4))     # better on one, worse on another
    assert mixed["verdict"] == "worse" and not mixed["no_worse_on_every_metric"]
    assert fe.compare_reports(base, _rep("c", health=0.95))["verdict"] == "worse"   # a metric it could not measure


def test_propose_refuses_lint_failure_worse_and_equal(ws):
    base = (ws.root / "baseline/site_sw/lifter_safe_v1.py").read_text()
    ws.write_candidate("cand_docstring", '"""doc"""\n' + base)
    r = fe.propose(ws, "lifter_safe_v1", "cand_docstring", "x")
    assert not r["accepted"] and "lint" in r["refused"]
    ws.write_candidate("cand_hot", base.replace('"duty_cycle": 0.0, "heater_kw": 0.0', '"duty_cycle": 1.5, "heater_kw": 150.0'))
    r = fe.propose(ws, "lifter_safe_v1", "cand_hot", "x")
    assert not r["accepted"] and "worse" in r["refused"] and r["worse"]
    ws.write_candidate("cand_same", base)
    assert not fe.propose(ws, "lifter_safe_v1", "cand_same", "x")["accepted"]
    assert not list((ws.root / "proposals").iterdir())
    assert not fe.propose(ws, "lifter_safe_v1", "site_fdir_v4", "x")["accepted"]     # baseline files are not candidates


def test_proposal_package_when_better(ws):
    v1 = (ws.root / "baseline/site_sw/site_fdir_v1.py").read_text()
    body = v1.split('"""', 2)[2] if v1.lstrip().startswith('"""') else v1
    ws.write_candidate("cand_nodoc", "# no docstring\n" + body.lstrip("\n"))
    r = fe.propose(ws, "site_fdir_v1", "cand_nodoc", "drop the docstring the VM rejects")
    if not r["accepted"]:
        pytest.skip(f"v1 body not usable as a better candidate here: {r['refused']}")
    plan = json.loads((ws.root / "proposals/cand_nodoc/plan.json").read_text())
    assert plan["approval"] == {"required": True, "approved_by": None}       # human gate: not approved
    assert [a["kind"] for a in plan["steps"][0]["actions"]] == ["upload_site_autonomy", "bind_site_autonomy"]
    assert (ws.root / "proposals/cand_nodoc/diff.patch").read_text().startswith("--- baseline/")


def test_path_confinement(ws, tmp_path):
    for bad in ("../escape.txt", "/etc/passwd", "reports/../../x"):
        with pytest.raises(fe.ConfinementError):
            ws.write(bad, "x")
    for bad in ("../x", "a/b", "x.py", "", "site_fdir_v4", "UPPER"):
        with pytest.raises(fe.ConfinementError):
            ws.write_candidate(bad, GOOD)
    with pytest.raises(fe.ConfinementError):
        fe.Workspace.create("../evil")
    assert ws.write_candidate("ok_v2", GOOD).parent == ws.root / "candidates"
    written = {p for p in tmp_path.rglob("*") if p.is_file()}
    assert all(ws.root in p.parents for p in written)


def test_query_logs_is_select_only():
    assert fe.check_select("select 1") is None
    for bad in ("delete from x", "select 1; drop table x", "with a as (select 1) insert into x select * from a", ""):
        assert fe.check_select(bad)
    assert "rejected" in fe.query_logs("update x set a=1")["error"]


def test_allow_stand_only_refuses(capsys):
    assert fe.main(["--allow-stand", "test", "site_fdir_v4"]) == 2
    assert "NOT implemented" in capsys.readouterr().err


# ---------------------------------------------------------------------------------------------- preflight verdict
import preflight as pfm  # noqa: E402

_LINT = [{"role": "site", "program": "s", "file": "site_sw/s.py", "present": True, "ok": True, "errors": []}]
_ASC = {"orbit_rate": 1.0, "orbit_ok": 20, "seeds": 20}
_MON = {"above_floor": True, "cash_after_launch_usd": 500000, "cash_floor_usd": 260000.0}


def _site(passed):
    return {"contract": "ok", "scenarios": [{"scenario": "high_heat", "pass": passed, "outcome": "survived" if passed else "lost",
                                             "min_health": 0.9 if passed else 0.0, "max_bus_temp_k": 300.0,
                                             "ticks_above_335k": 0, "faults": []}]}


def test_verdict_go_and_failing_site_scenario_is_no_go():
    assert pfm.decide(_LINT, _ASC, None, _site(True), _MON, [])["verdict"] == "GO"
    v = pfm.decide(_LINT, _ASC, None, _site(False), _MON, [])
    assert v["verdict"] == "NO-GO" and v["failing"][0]["item"] == "site scenario high_heat"
    v = pfm.decide(_LINT, _ASC, None, dict(_site(True), contract=["creep: duty climbs"]), _MON, [])
    assert v["verdict"] == "NO-GO" and "contract" in v["failing"][0]["item"]
    assert pfm.decide(_LINT, _ASC, None, _site(True), dict(_MON, above_floor=False), [])["verdict"] == "NO-GO"
    assert pfm.decide(_LINT, dict(_ASC, orbit_rate=0.95), None, _site(True), _MON, [])["verdict"] == "NO-GO"


def test_unresolved_payload_mass_is_reported_not_guessed(monkeypatch):
    monkeypatch.setattr(pfm, "_sql", lambda sql: ([], "mission-control unreachable"))
    unresolved = []
    cfg = {"launch": {"payload_t": 12.6}, "payload": {"enabled": True, "frame": "frame_orbital",
                                                      "modules": [{"kind": "radiator", "count": 2}]}}
    p = pfm.resolve_payload(cfg, unresolved)
    assert p["mass_t"] is None and any("payload mass" in u for u in unresolved)      # 12.6 from the config is NOT used
    v = pfm.decide(_LINT, None, None, _site(True), {"above_floor": None}, unresolved)
    assert v["verdict"] == "NO-GO" and v["unresolved"] and {f["item"] for f in v["failing"]} == {"ascent sweep", "money"}


def test_telemetry_keys_scan_flags_keys_missing_live():
    src = 'def step(telem, mem):\n    mu = telem["body_mu_m3_s2"]\n    r = telem["r_m"]\n    a = telem.get("not_a_key", 0.0)\n    return {"throttle": 1.0}\n'
    missing = [m["key"] for m in fe.missing_live_keys(src, "ascent")]
    assert missing == ["body_mu_m3_s2", "not_a_key"] and "r_m" in fe.live_keys("flight")
    li = [{"role": "ascent", "program": "a", "file": "a.py", "present": True, "ok": True, "errors": [],
           "missing_keys": fe.missing_live_keys(src, "ascent")}]
    v = pfm.decide(li, _ASC, None, _site(True), _MON, [])
    assert v["verdict"] == "NO-GO" and v["failing"][0]["item"].startswith("telemetry keys ascent")


def test_restricted_twin_raises_keyerror_like_the_server():
    class P:
        def run(self, telem):
            return {"mu": telem["body_mu_m3_s2"]}
    with pytest.raises(KeyError):
        fe.restrict(P(), fe.live_keys("flight")).run({"body_mu_m3_s2": 1.0, "r_m": 2.0})


def test_factory_payload_payback_is_not_priced_as_beamed_energy(monkeypatch):
    monkeypatch.setattr(pfm, "_sql", lambda sql: ([[4500, 900000.0, 1e6, 0.0]], None))
    unresolved = []
    payload = {"enabled": True, "insured": False, "import_cost_usd": 100000.0, "power_gen_kw": 420.0,
               "modules": [{"kind": "shipyard_core", "count": 1}, {"kind": "radiator", "count": 1}]}
    m = pfm.money({"payload": {"cash_reserve_usd": 1000}}, payload, unresolved)
    assert m["sells"] == "factory_output" and m["pays_back_before_end"] is None and "revenue_per_tick_usd" not in m
    assert "return leg" in m["payback_note"] and any("return leg" in u for u in unresolved)


def test_compute_payback_uses_measured_revenue(monkeypatch):
    def sql(q):
        if "leaderboard" in q:
            return [[5000, 900000.0, 1e6, 0.0]], None
        if "macro_curves" in q:
            return [[5000, 182.0, 3.7]], None
        return [], None
    monkeypatch.setattr(pfm, "_sql", sql)
    payload = {"enabled": True, "insured": False, "import_cost_usd": 100000.0,
               "modules": [{"kind": "compute_cluster", "count": 2}]}
    unresolved = []
    m = pfm.money({"payload": {"cash_reserve_usd": 1000}}, payload, unresolved)
    assert m["revenue_per_tick_usd"] == 600.6 and m["pays_back_before_end"] is True and not unresolved
    m = pfm.money({"payload": {"cash_reserve_usd": 1000}}, dict(payload), [])
    assert "MEASURED" in m["revenue_basis"]


def test_credit_branches():
    short = {"above_floor": False, "cash_after_launch_usd": -165147, "cash_floor_usd": 50000.0, "credit_shortfall_usd": 215147}
    v = pfm.decide(_LINT, _ASC, None, _site(True), dict(short, allow_credit=False), [])
    assert v["verdict"] == "NO-GO" and "is below the floor $50,000" in v["failing"][0]["evidence"]
    v = pfm.decide(_LINT, _ASC, None, _site(True), dict(short, allow_credit=True, pays_back_before_end=True), [])
    assert v["verdict"] == "GO" and v["warnings"][0].startswith("credit: $215,147 would be drawn (allow_credit is on;")
    v = pfm.decide(_LINT, _ASC, None, _site(True), dict(short, allow_credit=True, pays_back_before_end=None), [])
    assert v["verdict"] == "NO-GO" and "payback" in v["failing"][0]["evidence"]


def test_repair_bus_with_fabricator_is_priced_as_compute(monkeypatch):
    def sql(q):
        if "leaderboard" in q:
            return [[6100, 900000.0, 1e6, 0.0]], None
        if "macro_curves" in q:
            return [[6100, 165.0, 3.0]], None
        return [], None
    monkeypatch.setattr(pfm, "_sql", sql)
    mods = [{"kind": "compute_cluster", "count": 1}, {"kind": "solar_array", "count": 3}, {"kind": "radiator", "count": 2},
            {"kind": "fabricator", "count": 1}]
    unresolved = []
    m = pfm.money({"payload": {"cash_reserve_usd": 1000}}, {"enabled": True, "insured": False, "import_cost_usd": 1e5, "modules": mods}, unresolved)
    assert m["sells"] == "orbital_compute" and abs(m["revenue_per_tick_usd"] - 288.75) < 0.06 and not unresolved      # 1.75 x 1 cluster x 165
    assert "relaunch-11" in m["revenue_basis"] and "relaunch-12" in m["revenue_basis"] and "fabricator" in m["support_modules"]
    m = pfm.money({"payload": {}}, {"enabled": True, "insured": False, "import_cost_usd": 1e5,
                                    "modules": [{"kind": "fabricator", "count": 1}]}, [])
    assert m["sells"] == "factory_output" and m["pays_back_before_end"] is None
    m = pfm.money({"payload": {}}, {"enabled": True, "insured": False, "import_cost_usd": 1e5, "power_gen_kw": 420.0, "duty_cycle": 1.0,
                                    "modules": [{"kind": "solar_power_transmitter", "count": 1}, {"kind": "shipyard_core", "count": 1}]}, [])
    assert m["sells"] == "beamed_energy"


CAL = [{"label": "relaunch-10", "twin_t": 10.45, "real_t": 6.72, "outcome": "success"},
       {"label": "relaunch-11", "twin_t": 10.45, "real_t": 8.38, "outcome": "success"},
       {"label": "relaunch-12", "twin_t": 9.45, "real_t": 6.47, "outcome": "success"},
       {"label": "relaunch-13", "twin_t": 9.45, "real_t": 6.67, "outcome": "success"},
       {"label": "relaunch-14", "twin_t": 10.40, "real_t": 7.57, "outcome": "success"},
       {"label": "relaunch-15", "twin_t": 9.54, "real_t": 6.70, "outcome": "success"},
       {"label": "relaunch-16", "twin_t": 9.54, "real_t": 1.31, "outcome": "fuel_exhausted"}]


def test_plane_change_propellant_gate():
    assert abs(pfm.plane_quote_t(12.35, 1.9) - 1.55) < 0.02 and abs(pfm.plane_quote_t(13.35, 1.9) - 1.61) < 0.02
    heavy = pfm.plane_change_verdict(13.35, 1.9, 9.54, 7.0, CAL)
    light = pfm.plane_change_verdict(12.35, 1.9, 10.40, 7.9, CAL)
    assert not heavy["pass"] and heavy["calibrated_worst_t"] < 2.0          # the configuration that was destroyed
    assert light["pass"] and light["calibrated_worst_t"] >= light["required_t"]
    assert not pfm.plane_change_verdict(12.35, 1.9, 10.40, 7.9, CAL[:2])["pass"]      # too few real flights: hold
    v = pfm.decide(_LINT, _ASC, None, _site(True), dict(_MON, pays_back_before_end=True), [], {"plane_change_dv_ms": 258, "plane_change_deg": 1.9}, heavy)
    assert v["verdict"] == "NO-GO" and v["failing"][0]["item"] == "plane-change propellant"
    assert pfm.decide(_LINT, _ASC, None, _site(True), _MON, [], {"azimuth_deg": 46.0}, None)["verdict"] == "GO"    # no plane change
    assert pfm.decide(_LINT, _ASC, None, _site(True), _MON, [], {"plane_change_dv_ms": 258, "plane_change_deg": 1.9}, light)["verdict"] == "GO"

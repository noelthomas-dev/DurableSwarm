from pathlib import Path

import pytest

from sim.flight_twin import (Dispersion, booster_stand_state, simulate_ascent, simulate_booster,
                             simulate_docking, simulate_powered_descent, simulate_reentry)
from sim.physics import BODIES, apsides, atmosphere, nozzle, stage_dry_mass
from sim.site_twin import SCENARIOS, check_contract, run as site_run
from sim.vm_exec import Program, VmCompileError, VmError, load_program

ROOT = Path(__file__).resolve().parent.parent
FS = ROOT / "flight_sw"


def test_dry_mass_formula_matches_catalog_starter():
    # docs_physics s3 floor reproduces the catalog's starter stage dry masses
    assert stage_dry_mass("methalox", 410, 9, 890, 16, True) == pytest.approx(31.6272, abs=1e-3)
    assert stage_dry_mass("hydrolox", 110, 2, 580, 78, False) == pytest.approx(9.9887, abs=1e-3)


def test_nozzle_and_atmosphere():
    isp, eta = nozzle(378.0, 16.0, 0.0)
    assert isp == pytest.approx(356.558, abs=0.01) and eta == 1.0
    rho, p, a, h = atmosphere(BODIES["earth"], 0.0)
    assert rho == pytest.approx(1.225) and p == pytest.approx(101325.0)
    assert atmosphere(BODIES["earth"], 120_000.0)[0] == 0.0


def test_vis_viva_circular():
    mu, R = BODIES["earth"]["mu"], BODIES["earth"]["R"]
    r = R + 400e3
    apo, peri, e = apsides(r, 0.0, (mu / r) ** 0.5, mu, R)
    assert e < 1e-9 and apo == pytest.approx(400e3, abs=1) and peri == pytest.approx(400e3, abs=1)


def test_nominal_ascent_reaches_orbit_and_booster_lands():
    r = simulate_ascent(load_program(FS / "ascent_v1.py"), booster_program=load_program(FS / "booster_asds_v1.py"))
    assert r.outcome == "orbit_achieved", r.diagnostic
    assert 145e3 <= r.periapsis_m and r.ecc < 0.22
    assert r.peak_q_pa < 54_000 and r.max_ops_step < 4000
    assert r.booster is not None and r.booster.outcome == "landed", r.booster.diagnostic


@pytest.mark.parametrize("seed,payload,shear", [(3, 13.5, 0.0), (7, 0.0, 30.0), (11, 13.5, 15.0)])
def test_dispersed_ascents(seed, payload, shear):
    r = simulate_ascent(load_program(FS / "ascent_v1.py"), payload_t=payload, live_wind_shear_ms=shear,
                        disp=Dispersion.from_seed(seed), booster_program=load_program(FS / "booster_asds_v1.py"))
    assert r.outcome == "orbit_achieved", r.diagnostic
    assert r.booster.outcome == "landed", r.booster.diagnostic


def test_no_seco_script_fails():
    bad = Program("def step(telem, mem):\n    return {'throttle': 1.0, 'pitch_deg': 90.0}\n")
    r = simulate_ascent(bad, max_time_s=600)
    assert r.outcome != "orbit_achieved"


def test_other_phases():
    assert simulate_reentry(load_program(FS / "reentry_capsule_v1.py")).outcome == "landed"
    assert simulate_powered_descent(load_program(FS / "lunar_descent_v1.py")).outcome == "landed"
    assert simulate_docking(load_program(FS / "docking_vbar_v1.py")).outcome == "docked"
    st = booster_stand_state()
    assert simulate_booster(load_program(FS / "booster_asds_v1.py"), st, v_rot=st["v_rot"]).outcome == "landed"


def test_vm_budgets_and_errors():
    loop = Program("def step(telem, mem):\n    i = 0\n    while True:\n        i += 1\n    return {}\n")
    with pytest.raises(VmError, match="op budget"):
        loop.run({})
    with pytest.raises(VmError, match="ZeroDivisionError"):
        Program("def step(telem, mem):\n    return {'x': 1 / 0}\n").run({})
    with pytest.raises(VmCompileError):
        Program("def step(telem, mem):\n    return {'x': [i for i in range(3)]}\n")
    p = Program("def step(telem, mem):\n    mem['n'] = mem.get('n', 0) + 1\n    return {'n': mem['n']}\n")
    p.run({}); assert p.run({})["n"] == 2


def test_site_fdir_survives_all_surrogate_scenarios():
    for sc in SCENARIOS:
        res = site_run(load_program(ROOT / "site_sw/site_fdir_v1.py"), sc, 72)
        assert res["outcome"] == "survived", (sc, res)


def test_coolant_leak_replay_v1_fails_v4_survives():
    # replays the real Loop-A leak that cooked our compute buses (179 kPa, -17.7 kPa/tick, from tick 1395)
    v1 = site_run(load_program(ROOT / "site_sw/site_fdir_v1.py"), "coolant_leak", 72)
    assert v1["outcome"] != "survived" and any("Loop-A" in f for f in v1["faults"]), v1
    v4 = site_run(load_program(ROOT / "site_sw/site_fdir_v4.py"), "coolant_leak", 72)
    assert v4["outcome"] == "survived" and v4["overheat_ticks"] == 0, v4


def test_contract_catches_flown_v3_and_passes_v4():
    # v3 (thermal-fix-1) spiked bus 5 to 390.8 K on bind and bus 3 to 394.6 K after its duty cap crept back up
    v3 = check_contract(lambda: load_program(ROOT / "site_sw/site_fdir_v3.py"))
    for kind in ("attach", "creep", "null"):
        assert any(f.startswith(kind) for f in v3), (kind, v3)
    assert check_contract(lambda: load_program(ROOT / "site_sw/site_fdir_v4.py")) == []


def test_site_unhandled_latchup_is_punished():
    lazy = Program("def step_site(telem, mem):\n    return {'duty_cycle': 1.0}\n", "step_site", "site")
    res = site_run(lazy, "cme_storm", 72)
    assert any("sel_latched" in f for f in res["faults"])


def test_beam_program_passes_contract_and_leak_replay():
    load = lambda: load_program(ROOT / "site_sw/site_beam_v1.py")
    assert check_contract(load, max_duty=1.0) == []
    assert any(f.startswith("creep") for f in check_contract(load))      # would be wrong on a compute bus
    assert site_run(load(), "coolant_leak", 72)["outcome"] == "survived"

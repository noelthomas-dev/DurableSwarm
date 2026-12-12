"""step_site() site-autonomy simulation and the 7 HITL scenarios."""

from pathlib import Path

import pytest

from server_impl.physics import thermal
from server_impl.physics.site_scenarios import (
    COMMODITIES, DEPOSITS, SCENARIOS, build_site_telem, new_site_state, run_autonomy, run_site_tick,
)
from server_impl.vm import compile_program

SCRIPTS = Path(__file__).resolve().parents[1] / "server_impl" / "data" / "example_scripts"
DOC_KEYS = """tick node_id in_transit solar_flux ticks_to_lighting_change env_temp_k ambient_temp_k bus_temp_k solar_gen_kw
nuclear_gen_kw base_draw_kw recipe_energy_mult full_duty_draw_kw heat_gen_kw heat_reject_kw battery_kwh battery_cap_kwh
battery_pct last_power_ratio last_thermal_ratio loop_a_kpa loop_b_kpa coolant_loop_cmd heater_kw_cmd cryocooler_kw_cmd
lox_ullage_kpa lh2_ullage_kpa lch4_ullage_kpa fuel_lox_t fuel_lh2_t fuel_lch4_t drill_rpm drill_bit_temp_k auger_glaze_mm
auger_motor_amps stack_fouling stack_temp_k cell_voltage_v solar_dust_coat gimbal_az_deg edac_seu_count sel_latched health
tps_integrity repair_parts_needed_t flare_active cme_eta_ticks in_conjunction has_active_fault anomaly_code fault_stress
recipe_streak orbital_debris_t collision_risk_pct public_beacon storage_used_t storage_cap_t""".split()


@pytest.fixture(scope="module")
def fdir():
    return compile_program((SCRIPTS / "site_fdir.py").read_text(), "step_site")


@pytest.fixture(scope="module")
def noop():
    return compile_program("def step_site(telem, mem):\n    return {}\n", "step_site")


def test_site_telem_keys():
    t = build_site_telem(new_site_state(), {"tick": 3})
    for k in DOC_KEYS:
        assert k in t, k
    assert len(COMMODITIES) == 18
    for c in COMMODITIES:
        assert f"inv_{c}" in t
    for d in DEPOSITS:
        assert f"dep_{d}" in t


@pytest.mark.parametrize("scenario", ["lunar_night", "cme_storm", "cryo_boiloff", "high_heat", "silica_glaze",
                                      "kessler_debris", "orbital_conjunction"])
def test_fdir_survives(fdir, scenario):
    r = run_autonomy(fdir, scenario, 72, 42)
    assert r["outcome"] == "survived", (scenario, r["min_health"], r["events"][-5:])
    assert r["ticks_run"] == 72 and len(r["trace"]) == 72


def test_noop_fails_somewhere(noop):
    outcomes = {s: run_autonomy(noop, s, 72, 42)["outcome"] for s in SCENARIOS}
    assert outcomes["cme_storm"] in ("lost", "degraded")
    assert outcomes["lunar_night"] in ("lost", "degraded")
    assert sum(o != "survived" for o in outcomes.values()) >= 3


def test_vm_error_latches(fdir):
    boom = compile_program("def step_site(telem, mem):\n    return {'duty_cycle': 1 / 0}\n", "step_site")
    r = run_autonomy(boom, "lunar_night", 5, 1)
    assert r["outcome"] == "vm_error" and r["vm_errors"] == 5 and "division by zero" in r["first_vm_error"]


def test_sel_latch_needs_power_cycle():
    s = new_site_state()
    s["sel_latched"] = True
    noop = compile_program("def step_site(telem, mem):\n    return {'duty_cycle': 0.2}\n", "step_site")
    rep = run_site_tick(noop, s, {"tick": 0, "solar_flux": 1.0, "env_temp_k": 250.0}, {})
    assert rep["latched"] and s["sel_latched"] and rep["effective_duty"] >= 1.0 * s["last_thermal_ratio"] - 1e-9
    cycle = compile_program("def step_site(telem, mem):\n    return {'avionics_power_cycle': telem['sel_latched'], 'duty_cycle': 0.2}\n", "step_site")
    rep = run_site_tick(cycle, s, {"tick": 1, "solar_flux": 1.0, "env_temp_k": 250.0}, {})
    assert not s["sel_latched"]


def test_ticks_clamped_and_unknown_scenario(fdir):
    assert run_autonomy(fdir, "lunar_night", 400, 42)["ticks_run"] == 72
    with pytest.raises(ValueError):
        run_autonomy(fdir, "nope", 10, 1)


def test_thermal_formulas():
    assert thermal.louver(250.0) == 0.045 and thermal.louver(300.0) == 1.0
    assert thermal.radiator_rejection_kw(10.0, 309.6, 0.0) == pytest.approx(10.0, rel=0.01)
    assert thermal.carnot_cop(20.3, 300.0) == pytest.approx(max(0.005, 0.28 * 20.3 / (300 - 20.3)))
    assert thermal.battery_derate(250.0) == 1.0 and thermal.battery_derate(228.0) == pytest.approx(1 / (1 + 2.2 + 4.5))
    assert thermal.mli_leak_kw(20.0, 300.0, 100.0) == pytest.approx((0.011 + 0.015) * 200.0)

"""0.5 s polar RK4 flight engine tests (docs_physics §4) using bp_starter_lifter_mk1."""

import time
from pathlib import Path

import pytest

from server_impl.data.blueprints import STARTER_BLUEPRINTS, STARTER_LIFTER
from server_impl.physics.flight import run_flight
from server_impl.physics.flight_common import TELEM_KEYS, apsides
from server_impl.physics.propulsion import BlueprintError, finalize_parametric_blueprint, isp_vac, nozzle_eta, stage_dry_mass_floor
from server_impl.vm import compile_program

SCRIPTS = Path(__file__).resolve().parents[1] / "server_impl" / "data" / "example_scripts"
CAPE = {"id": "earth_cape_canaveral", "lat_deg": 28.57, "lon_deg": -80.6, "elevation_m": 3.0,
        "min_azimuth_deg": 35.0, "max_azimuth_deg": 120.0}


def prog(name: str, entry: str = "step"):
    return compile_program((SCRIPTS / name).read_text(), entry)


@pytest.fixture(scope="module")
def good():
    return prog("ascent_leo.py")


@pytest.fixture(scope="module")
def booster():
    return prog("booster_asds.py")


def test_starter_blueprint_matches_quickstart():
    bp = STARTER_BLUEPRINTS["bp_starter_lifter_mk1"]
    s1, s2 = bp["stages"]
    assert (s1["propellant"], s1["propellant_mass_t"], s1["engine_count"], s1["thrust_per_engine_kn"]) == ("methalox", 410.0, 9, 890.0)
    assert (s2["propellant"], s2["propellant_mass_t"], s2["engine_count"], s2["thrust_per_engine_kn"]) == ("hydrolox", 110.0, 2, 580.0)
    assert s1["reusable"] and not s2["reusable"]
    assert s1["lox_capacity_t"] == pytest.approx(319.8) and s1["fuel_capacity_t"] == pytest.approx(90.2)
    assert s2["lox_capacity_t"] == pytest.approx(94.27) and s2["fuel_capacity_t"] == pytest.approx(15.73)
    assert bp["fairing"]["max_q_pa"] == 54_000.0 and bp["cargo_capacity_t"] == 13.5
    assert 1.4e6 <= bp["build_cost_usd"] <= 1.8e6
    # documented dry-mass floor
    assert s1["dry_mass_t"] == pytest.approx(410 * 0.048 + 8010 / 1150 + 0.004 * 8 + 4.5 + 0.45, rel=1e-4)


def test_propulsion_formulas():
    assert isp_vac("methalox", 8.0) == pytest.approx(378.0 * 0.91)
    assert isp_vac("methalox", 120.0) == pytest.approx(378.0 * 1.04)
    assert nozzle_eta(0.0, 16.0) == 1.0
    assert nozzle_eta(101_325.0, 16.0) == pytest.approx(1 - (0.045 + 0.0072 * 16))
    assert nozzle_eta(101_325.0, 120.0) == pytest.approx(0.28)
    assert stage_dry_mass_floor({"propellant": "xenon_hall", "propellant_mass_t": 1.0, "engine_count": 1,
                                 "thrust_per_engine_kn": 0.01, "nozzle_expansion_ratio": 8.0}) >= 0.6
    with pytest.raises(BlueprintError):
        finalize_parametric_blueprint({"name": "x", "stages": [{"propellant": "methalox", "propellant_mass_t": 700.0,
                                                                 "engine_count": 9, "thrust_per_engine_kn": 900.0}]})
    with pytest.raises(BlueprintError):
        finalize_parametric_blueprint({"name": "x", "stages": [{"propellant": "methalox", "propellant_mass_t": 100.0,
                                                                 "engine_count": 33, "thrust_per_engine_kn": 1000.0}]})
    vac = finalize_parametric_blueprint({"name": "tug", "cargo_capacity_t": 100.0, "stages": [
        {"propellant": "hydrolox", "propellant_mass_t": 50.0, "engine_count": 1, "thrust_per_engine_kn": 100.0}]})
    assert vac["vacuum_only"] is True


def test_good_ascent_reaches_orbit(good):
    t0 = time.perf_counter()
    r = run_flight("ascent", STARTER_LIFTER, program=good, spaceport=CAPE, launch_azimuth_deg=45.0)
    elapsed = time.perf_counter() - t0
    assert r["success"] and r["outcome"] == "success" and r["stand_outcome"] == "orbit_achieved", r["diagnostic"]
    assert 145_000 <= r["achieved_periapsis_m"] < r["achieved_apoapsis_m"] < 4 * 400_000
    assert r["peak_q_pa"] < 54_000 and r["peak_g_load"] < 13.0
    assert 400 < r["flight_time_s"] < 800
    assert 8_500 < r["delta_v_expended_ms"] < 11_500
    assert r["achieved_inclination_deg"] == pytest.approx(51.6, abs=0.1)  # cos(i) = cos(lat) sin(az)
    assert any("SECO" in e for e in r["events"]) and any("separation" in e for e in r["events"])
    assert r["telemetry"] and r["telemetry"][0]["t"] == 0.0
    assert elapsed < 2.0


def test_good_ascent_with_full_payload(good):
    r = run_flight("ascent", STARTER_LIFTER, program=good, spaceport=CAPE, launch_azimuth_deg=45.0, payload_mass_t=13.5)
    assert r["success"], r["diagnostic"]


@pytest.mark.parametrize("seed", range(20))
def test_good_ascent_dispersions(good, seed):
    r = run_flight("ascent", STARTER_LIFTER, program=good, spaceport=CAPE, launch_azimuth_deg=45.0,
                   payload_mass_t=13.5 if seed % 2 else 0.0, dispersion_seed=seed, wind_shear_ms=20.0)
    assert r["success"], r["diagnostic"]


def test_bad_ascent_fails():
    r = run_flight("ascent", STARTER_LIFTER, program=prog("ascent_bad.py"), spaceport=CAPE, launch_azimuth_deg=45.0)
    assert not r["success"] and r["outcome"] == "failure"
    assert r["stand_outcome"] in {"rud_max_q", "crashed", "timeout", "rud_aero_aoa"}


def test_seco_outside_envelope_is_not_orbit(good):
    # cut the engines early: SECO commanded but periapsis far below 145 km -> no orbit
    src = (SCRIPTS / "ascent_leo.py").read_text().replace("PERI_TARGET_M = 152000.0", "PERI_TARGET_M = -6000000.0")
    r = run_flight("ascent", STARTER_LIFTER, program=compile_program(src), spaceport=CAPE, launch_azimuth_deg=45.0)
    assert not r["success"]


def test_script_error_and_vm_error_outcomes():
    not_dict = compile_program("def step(telem, mem):\n    return 5\n")
    assert run_flight("ascent", STARTER_LIFTER, program=not_dict)["stand_outcome"] == "script_error"
    bad_range = compile_program("def step(telem, mem):\n    return {'throttle': 1.0, 'pitch_deg': 120.0}\n")
    r = run_flight("ascent", STARTER_LIFTER, program=bad_range)
    assert r["stand_outcome"] == "script_error" and "pitch_deg" in r["diagnostic"]
    key_err = compile_program("def step(telem, mem):\n    return {'throttle': telem['apoapsis_m']}\n")
    r = run_flight("ascent", STARTER_LIFTER, program=key_err)
    assert r["stand_outcome"] == "vm_error" and "apoapsis_m" in r["diagnostic"]
    loop = compile_program("def step(telem, mem):\n    while True:\n        pass\n")
    assert run_flight("ascent", STARTER_LIFTER, program=loop)["stand_outcome"] == "vm_error"


def test_telem_has_all_documented_keys_and_no_helpers():
    seen = {}
    spy = compile_program("def step(telem, mem):\n    for k in telem:\n        mem[k] = 1\n    return {'throttle': 0.0}\n")
    r = run_flight("ascent", STARTER_LIFTER, program=spy)
    assert r["stand_outcome"] == "no_liftoff"
    src = "def step(telem, mem):\n    return {'throttle': 0.0, 'n': len(telem), 'has_apo': 'apoapsis_m' in telem}\n"
    p = compile_program(src)
    from server_impl.physics.flight_common import base_telem, body_ctx
    t = base_telem("ascent", body_ctx("earth"))
    out = p.run(t, seen, 4000)
    assert out["n"] == len(TELEM_KEYS) and out["has_apo"] is False
    for k in ("apoapsis_m", "periapsis_m", "target_orb_vel_ms", "max_accel_ms2", "twr_local", "stopping_dist_m"):
        assert k not in TELEM_KEYS
    assert len(TELEM_KEYS) == len(set(TELEM_KEYS)) == 60  # 23 kinematic + 20 aero/prop + 17 EDL/docking keys (docs §2.1)


def test_apsides_vis_viva():
    mu, R = 3.986004418e14, 6_371_000.0
    r = R + 400_000.0
    v = (mu / r) ** 0.5
    apo, peri, e, _ = apsides(r, 0.0, v, mu, R)
    assert apo == pytest.approx(400_000.0, abs=1.0) and peri == pytest.approx(400_000.0, abs=1.0) and e < 1e-9


def test_booster_recovery_asds(good, booster):
    r = run_flight("ascent", STARTER_LIFTER, program=good, booster_program=booster, spaceport=CAPE, launch_azimuth_deg=45.0)
    assert r["success"], r["diagnostic"]
    assert r["booster_recovered"] is True and r["booster_outcome"] == "landed_asds"
    assert r["booster_touchdown_ms"] <= 3.5 and r["booster_telemetry"]


def test_booster_without_program_is_expended(good):
    r = run_flight("ascent", STARTER_LIFTER, program=good, spaceport=CAPE, launch_azimuth_deg=45.0)
    assert r["booster_recovered"] is False and r["booster_outcome"] == "expended_no_program"


def test_standalone_booster_landing_stand(booster):
    r = run_flight("booster_landing", STARTER_LIFTER, booster_program=booster, spaceport=CAPE, launch_azimuth_deg=45.0)
    assert r["success"] and r["stand_outcome"] in ("landed_asds", "landed_rtls"), r["diagnostic"]
    omitted_pitch = compile_program("def step(telem, mem):\n    return {'throttle': 1.0}\n")  # holds +90, never lands
    r2 = run_flight("booster_landing", STARTER_LIFTER, program=omitted_pitch, spaceport=CAPE)
    assert not r2["success"]


def test_other_phases_run():
    cap = finalize_parametric_blueprint({"name": "capsule", "stages": [
        {"propellant": "hydrolox", "propellant_mass_t": 4.0, "engine_count": 1, "thrust_per_engine_kn": 60.0,
         "nozzle_expansion_ratio": 40.0}], "heatshield": {"diameter_m": 4.0, "ablator_mass_t": 1.2, "lift_to_drag": 0.3,
                                                           "has_chutes": True}})
    r = run_flight("atmospheric_reentry", cap, program=prog("reentry_capsule.py"))
    assert r["success"] and r["stand_outcome"] == "landed", r["diagnostic"]
    r = run_flight("atmospheric_reentry", STARTER_LIFTER, program=prog("reentry_capsule.py"))
    assert r["stand_outcome"] == "rud_burn_through"
    for body in ("moon", "mars", "mars_phobos"):
        r = run_flight("powered_descent", STARTER_LIFTER, program=prog("descent_lander.py"), body_id=body)
        assert r["success"], (body, r["diagnostic"])
    r = run_flight("orbital_docking", STARTER_LIFTER, program=prog("docking_vbar.py"))
    assert r["success"] and r["stand_outcome"] == "docked", r["diagnostic"]


def test_vacuum_engine_in_atmosphere_rud():
    ntp = finalize_parametric_blueprint({"name": "ntp", "stages": [
        {"propellant": "lh2_ntp", "propellant_mass_t": 50.0, "engine_count": 1, "thrust_per_engine_kn": 300.0}]})
    p = compile_program("def step(telem, mem):\n    return {'throttle': 1.0, 'pitch_deg': 90.0}\n")
    r = run_flight("ascent", ntp, program=p, spaceport=CAPE, launch_azimuth_deg=90.0)
    assert r["stand_outcome"] == "rud_engine_atmospheric_block"

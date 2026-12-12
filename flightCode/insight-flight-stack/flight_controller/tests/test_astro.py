import math

import pytest

from astro.azimuth import achieved_inclination, evaluate_earth_azimuth, solve_corridor
from astro.kepler import Ephemeris, solve_kepler_e
from astro.lambert import lambert
from astro.porkchop import best_moon, oberth

ELEMENTS = {
    "earth": {"semi_major_axis_km": 149598020.3, "eccentricity": 0.016709, "inclination_deg": 5e-05,
              "lon_asc_node_deg": -11.26064, "arg_periapsis_deg": 114.20783, "mean_anomaly_epoch_deg": 358.617,
              "orbital_period_hours": 8766.1787, "parent": "sun"},
    "moon": {"semi_major_axis_km": 384400.0, "eccentricity": 0.0549, "inclination_deg": 5.145,
             "lon_asc_node_deg": 125.08, "arg_periapsis_deg": 318.15, "mean_anomaly_epoch_deg": 135.27,
             "orbital_period_hours": 658.8454, "parent": "earth"},
}


def test_lambert_curtis_example_5_2():
    v1, v2 = lambert((5000, 10000, 2100), (-14600, 2500, 7000), 3600, 398600)
    assert v1 == pytest.approx((-5.9925, 1.9254, 3.2456), abs=1e-3)
    assert v2 == pytest.approx((-3.3125, -4.1966, -0.38529), abs=1e-3)


def test_lambert_hohmann_like_half_orbit():
    mu, r1, r2 = 398600.4418, 7000.0, 14000.0
    a = (r1 + r2) / 2
    tof = math.pi * math.sqrt(a ** 3 / mu)
    v1, _ = lambert((r1, 0, 0), (-r2 * math.cos(math.radians(1)), r2 * math.sin(math.radians(1)), 0), tof, mu)
    assert math.hypot(*v1) == pytest.approx(math.sqrt(mu * (2 / r1 - 1 / a)), rel=0.02)


def test_cookbook_azimuth_value():
    # cb_astrodynamics-workbench expected output
    assert evaluate_earth_azimuth(28.57, 35.0, 120.0, 51.64) == (45.0, 288.83, 3.95)


def test_corridor_solver_direct_and_fallback():
    cape = {"id": "cape", "lat_deg": 28.57, "min_azimuth_deg": 35.0, "max_azimuth_deg": 120.0}
    r = solve_corridor(cape, 51.64)
    assert r["direct"] and r["dv_plane_ms"] < 1.0 and achieved_inclination(28.57, r["azimuth_deg"]) == pytest.approx(51.64, abs=0.01)
    vbg = {"id": "vbg", "lat_deg": 34.74, "min_azimuth_deg": 147.0, "max_azimuth_deg": 235.0}
    r2 = solve_corridor(vbg, 51.64)
    assert not r2["direct"] and r2["dv_plane_ms"] > 500
    assert solve_corridor(vbg, 97.6)["direct"]


def test_kepler_and_moon_distance():
    E = solve_kepler_e(1.0, 0.5)
    assert E - 0.5 * math.sin(E) == pytest.approx(1.0, abs=1e-12)
    eph = Ephemeris(ELEMENTS)
    for tick in (0, 100, 1000):
        p, _ = eph.at_tick("moon", tick, "earth")
        assert 363_000 < math.dist(p, (0, 0, 0)) < 406_000


def test_moon_porkchop_picks_reasonable_tof():
    best = best_moon(Ephemeris(ELEMENTS), 1000)["best"]
    assert 60 <= best["tof_hours"] <= 240
    assert 2.9 < best["dv_depart_kms"] < 3.4      # TLI from LEO is ~3.1 km/s
    assert oberth(0.0, 398600.4418, 6778.0) == pytest.approx(math.sqrt(2 * 398600.4418 / 6778) - math.sqrt(398600.4418 / 6778))

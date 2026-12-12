"""Astrodynamics, launch geometry, weather and comms checks (fork C data + physics)."""

import math

from server_impl.data.nodes import NODES_BY_ID
from server_impl.data.spaceports import SPACEPORTS, SPACEPORTS_BY_ID
from server_impl.data.bodies import BODY_ELEMENTS
from server_impl.data.catalog import build_catalog
from server_impl.physics import comms, kepler, lambert, launch_geometry
from server_impl.physics.weather import WeatherModel


def test_catalog_shape():
    c = build_catalog()
    assert len(c["earth_spaceports"]) == 50
    assert len(c["modules"]) == 27
    assert len(c["commodities"]) == 18
    for k in ("bodies", "commodities", "earth_spaceports", "modules", "nodes", "orbital_elements", "recipes"):
        assert k in c
    assert all("deposits" not in n and "quirks" not in n for n in c["nodes"])
    cape = SPACEPORTS_BY_ID["earth_cape_canaveral"]
    assert (cape["lat_deg"], cape["min_azimuth_deg"], cape["max_azimuth_deg"]) == (28.57, 35.0, 120.0)
    assert len({s["id"] for s in SPACEPORTS}) == 50


def test_azimuth_cookbook_value():
    assert launch_geometry.evaluate_earth_azimuth(28.57, 35.0, 120.0, 51.64) == (45.0, 288.83, 3.95)
    cape = SPACEPORTS_BY_ID["earth_cape_canaveral"]
    assert launch_geometry.check_azimuth(cape, 45.0)
    assert not launch_geometry.check_azimuth(cape, 30.0)
    assert abs(launch_geometry.achieved_inclination_deg(0.0, 90.0)) < 1e-9


def test_kepler_period_roundtrip():
    el = BODY_ELEMENTS["mars"]["orbital_elements"]
    p_ticks = el["orbital_period_hours"] / 8.64
    a = kepler.position_km(el, 0)
    b = kepler.position_km(el, p_ticks)
    assert math.dist(a, b) < 1.0  # km
    r = math.dist((0, 0, 0), a)
    assert el["semi_major_axis_km"] * (1 - el["eccentricity"]) - 1 <= r <= el["semi_major_axis_km"] * (1 + el["eccentricity"]) + 1
    # velocity consistent with vis-viva
    rv, vv = kepler.state_km(el, 123.0)
    mu = BODY_ELEMENTS["sun"]["mu_km3_s2"]
    v2 = sum(c * c for c in vv)
    assert abs(v2 - mu * (2 / math.dist((0, 0, 0), rv) - 1 / el["semi_major_axis_km"])) / v2 < 1e-9


def test_lambert_matches_hohmann_geometry():
    mu = 398600.4418
    r1 = (6778.0, 0.0, 0.0)
    r2 = (-42164.0, 1.0, 0.0)
    dv1, dv2, t_h = lambert.hohmann(mu, 6778.0, 42164.0)
    v1, v2 = lambert.solve(r1, r2, t_h, mu)
    vc1 = math.sqrt(mu / 6778.0)
    assert abs(math.hypot(*v1) - (vc1 + dv1)) < 0.02  # km/s


def test_leo_to_geo_dv():
    res = lambert.transfer_cost("leo_equatorial", "geo_ring", 0, 5.4)
    assert res["feasible"], res
    assert 3700 < res["total_dv_ms"] < 4100
    too_fast = lambert.transfer_cost("leo_equatorial", "geo_ring", 0, 1.0)
    assert not too_fast["feasible"]
    bad = lambert.transfer_cost("leo_equatorial", "geo_ring", 0, 0.5)
    assert not bad["feasible"] and "tof_hours" in bad["reason"]


def test_earth_moon_and_mars():
    moon = lambert.transfer_cost("leo_return", "llo_depot", 100, 96.0)
    assert moon["feasible"], moon
    assert 3000 < moon["total_dv_ms"] < 6000
    best = None
    for dep in range(0, 2400, 10):
        r = lambert.transfer_cost("leo_return", "lmo_depot", dep, 6000.0)
        if r["feasible"] and (best is None or r["total_dv_ms"] < best[1]["total_dv_ms"]):
            best = (dep, r)
    assert best is not None
    assert 4500 < best[1]["total_dv_ms"] < 9000, best


def test_weather_deterministic_and_varied():
    w1, w2 = WeatherModel(7), WeatherModel(7)
    seen = set()
    for t in range(0, 2000, 7):
        for sp in SPACEPORTS:
            a = w1.sample(sp, t, with_eta=False)
            seen.add(a["clearance"])
        if seen == {"clear", "caution", "scrub"}:
            break
    assert seen == {"clear", "caution", "scrub"}
    sp = SPACEPORTS[0]
    assert w1.sample(sp, 55) == w2.sample(sp, 55)
    s = w1.sample(sp, 55)
    assert set(s) == {"spaceport_id", "wind_shear_ms", "cloud_cover", "lightning_risk", "clearance", "next_clear_eta_ticks"}


def test_weather_clear_rate_reasonable():
    w = WeatherModel(1)
    cape = SPACEPORTS_BY_ID["earth_cape_canaveral"]
    clear = sum(w.sample(cape, t, with_eta=False)["clearance"] == "clear" for t in range(500))
    assert 0.35 * 500 < clear < 0.95 * 500, clear


def test_comms_tiers():
    leo = comms.link_for([-80.65], NODES_BY_ID["leo_return"], 10)
    assert leo["link_tier"] == "high_gain_pass" and leo["light_lag_ticks"] == 0
    far = comms.link_for([-80.65], NODES_BY_ID["farside_relay"], 10)
    assert far["link_tier"] == "occluded_blackout"
    relayed = comms.link_for([-80.65], NODES_BY_ID["farside_relay"], 10, {"eml2_halo"})
    assert relayed["link_tier"] != "occluded_blackout"
    tiers = {comms.link_for([-80.65], "shackleton_rim", t)["link_tier"] for t in range(20)}
    assert {"high_gain_pass", "low_rate_beacon"} <= tiers
    mars = comms.link_for([-80.65, 100.0], "mars_jezero", 3)
    assert mars["light_lag_ticks"] >= 1
    assert comms.friis_kbps(0.0026) == 500000.0
    assert comms.friis_kbps(1.5) < 1000

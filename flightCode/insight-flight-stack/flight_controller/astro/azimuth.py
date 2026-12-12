"""Earth launch azimuth / inclination corridor solver (docs_physics s2, cookbook astrodynamics-workbench).

    v_rot           = 465.1 * cos(lat) * sin(az)                     (m/s)
    cos(inc_ach)    = cos(lat) * sin(az)
    dv_plane        = 2 * v_orb * sin(|inc_ach - inc_target| / 2)     (paid by the upper stage)

launch_transit needs an explicit launch_azimuth_deg inside [min_azimuth_deg, max_azimuth_deg].
"""
from __future__ import annotations

import math

V_EQ_EARTH = 465.1


def achieved_inclination(lat_deg: float, az_deg: float) -> float:
    c = math.cos(math.radians(lat_deg)) * math.sin(math.radians(az_deg))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def evaluate_earth_azimuth(lat_deg: float, min_az_deg: float, max_az_deg: float, target_inc_deg: float,
                           target_v_orb_ms: float = 7668.0) -> tuple[float, float, float]:
    """Cookbook scan (0.25 deg grid): returns (best_az_deg, v_rot_ms, dv_plane_ms) minimising dv_plane - v_rot."""
    lat = math.radians(lat_deg)
    best = None
    steps = max(1, int(round((max_az_deg - min_az_deg) * 4)))
    for i in range(steps + 1):
        az_deg = min_az_deg + (max_az_deg - min_az_deg) * (i / steps)
        sin_az = math.sin(math.radians(az_deg))
        inc = math.degrees(math.acos(max(-1.0, min(1.0, math.cos(lat) * sin_az))))
        dv_plane = 2.0 * target_v_orb_ms * math.sin(math.radians(abs(inc - target_inc_deg)) / 2.0)
        v_rot = V_EQ_EARTH * math.cos(lat) * sin_az
        cost = dv_plane - v_rot
        if best is None or cost < best[0]:
            best = (cost, az_deg, v_rot, dv_plane)
    assert best is not None
    return round(best[1], 3), round(best[2], 2), round(best[3], 2)


def solve_corridor(spaceport: dict, target_inc_deg: float, target_v_orb_ms: float = 7668.0) -> dict:
    """Exact direct-ascent azimuths for a target inclination, checked against the spaceport corridor.

    Returns {azimuth_deg, inc_achieved_deg, dv_plane_ms, v_rot_ms, direct (bool), candidates}.
    Falls back to the cookbook cost scan when no exact solution lies inside the corridor.
    """
    lat = spaceport["lat_deg"]
    lo, hi = spaceport["min_azimuth_deg"], spaceport["max_azimuth_deg"]
    c = math.cos(math.radians(target_inc_deg)) / math.cos(math.radians(lat))
    cands = []
    if abs(c) <= 1.0:
        a = math.degrees(math.asin(c))
        for az in sorted({a % 360.0, (180.0 - a) % 360.0}):
            if lo - 1e-9 <= az <= hi + 1e-9:
                cands.append(az)
    if cands:
        az = max(cands, key=lambda z: math.sin(math.radians(z)))  # prefer more rotational assist
        direct = True
    else:
        az, _, _ = evaluate_earth_azimuth(lat, lo, hi, target_inc_deg, target_v_orb_ms)
        direct = False
    inc = achieved_inclination(lat, az)
    dv_plane = 2.0 * target_v_orb_ms * math.sin(math.radians(abs(inc - target_inc_deg)) / 2.0)
    return {"spaceport_id": spaceport.get("id"), "azimuth_deg": round(az, 3), "inc_achieved_deg": round(inc, 3),
            "dv_plane_ms": round(dv_plane, 2), "v_rot_ms": round(V_EQ_EARTH * math.cos(math.radians(lat))
                                                                * math.sin(math.radians(az)), 2),
            "direct": direct, "candidates": [round(x, 3) for x in cands], "corridor": [lo, hi]}


def corridor_table(catalog: dict, shell_id: str = "leo_return") -> list[dict]:
    """One row per spaceport for a target Earth shell (inclination from catalog earth_orbital_shells)."""
    shells = {s["id"]: s for s in catalog.get("earth_orbital_shells") or catalog.get("nodes", [])}
    shell = shells[shell_id]
    mu = 398_600.4418
    v_orb = math.sqrt(mu / shell["semi_major_axis_km"]) * 1000.0
    rows = []
    for sp in catalog["earth_spaceports"]:
        row = solve_corridor(sp, shell["inclination_deg"], v_orb)
        row["lat_deg"] = sp["lat_deg"]
        rows.append(row)
    return sorted(rows, key=lambda r: (r["dv_plane_ms"], -r["v_rot_ms"]))

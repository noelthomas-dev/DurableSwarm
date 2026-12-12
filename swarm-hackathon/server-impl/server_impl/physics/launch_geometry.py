"""Earth launch geometry (docs_physics §2, cookbook astrodynamics-workbench).

All documented:
  v_rot = 465.1 * cos(lat) * sin(az)
  cos(inc_achieved) = cos(lat) * sin(az)
  dv_plane = 2 * v_orb * sin(|inc_achieved - inc_target| / 2)
  launch_azimuth_deg (0 = N, 90 = E) must lie in [min_azimuth_deg, max_azimuth_deg].
`evaluate_earth_azimuth` is the cookbook function verbatim; for
(28.57, 35, 120, 51.64) it returns (45.0, 288.83, 3.95).
"""

from __future__ import annotations

import math

V_EQ_EARTH = 465.1


def check_azimuth(spaceport: dict, az_deg: float) -> bool:
    """True when az lies inside the spaceport corridor (inclusive; supports wrap-around corridors)."""
    if az_deg is None or not math.isfinite(az_deg):
        return False
    lo, hi = float(spaceport["min_azimuth_deg"]), float(spaceport["max_azimuth_deg"])
    if lo <= hi:
        return lo <= az_deg <= hi
    a = az_deg % 360.0
    return a >= lo % 360.0 or a <= hi % 360.0


def achieved_inclination_deg(lat_deg: float, az_deg: float) -> float:
    cos_inc = max(-1.0, min(1.0, math.cos(math.radians(lat_deg)) * math.sin(math.radians(az_deg))))
    return math.degrees(math.acos(cos_inc))


def v_rot(lat_deg: float, az_deg: float) -> float:
    return V_EQ_EARTH * math.cos(math.radians(lat_deg)) * math.sin(math.radians(az_deg))


def dv_plane(v_orb_ms: float, inc_achieved_deg: float, inc_target_deg: float) -> float:
    return 2.0 * v_orb_ms * math.sin(math.radians(abs(inc_achieved_deg - inc_target_deg)) / 2.0)


def evaluate_earth_azimuth(lat_deg: float, min_az_deg: float, max_az_deg: float, target_inc_deg: float,
                           target_v_orb_ms: float = 7668.0) -> tuple[float, float, float]:
    """Scan a corridor and return (best_az_deg, v_rot_ms, dv_plane_ms) (cookbook, verbatim logic)."""
    lat = math.radians(lat_deg)
    best = None
    steps = max(1, int(round((max_az_deg - min_az_deg) * 4)))
    for i in range(steps + 1):
        az_deg = min_az_deg + (max_az_deg - min_az_deg) * (i / steps)
        sin_az = math.sin(math.radians(az_deg))
        cos_inc = max(-1.0, min(1.0, math.cos(lat) * sin_az))
        inc_achieved = math.degrees(math.acos(cos_inc))
        dvp = 2.0 * target_v_orb_ms * math.sin(math.radians(abs(inc_achieved - target_inc_deg)) / 2.0)
        vr = V_EQ_EARTH * math.cos(lat) * sin_az
        effective_cost = dvp - vr
        if best is None or effective_cost < best[0]:
            best = (effective_cost, az_deg, vr, dvp)
    assert best is not None
    return round(best[1], 3), round(best[2], 2), round(best[3], 2)

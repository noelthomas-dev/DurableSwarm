"""J2000 Keplerian propagation of /v1/catalog orbital_elements (docs_physics s3, cookbook astrodynamics-workbench).

    M(t) = M0 + 2*pi * t_hours / T_hours,  t_hours = tick * 8.64
    E - e sin E = M
    perifocal -> parent frame by (inc, RAAN, argp); parent frames chain up (Moon -> Earth -> Sun).

Distances in km, velocities in km/s. Velocity uses the parent's GM; when a body record has no GM we fall back to
the documented constants (MU_* in docs_physics s1) and published values for the rest.
"""
from __future__ import annotations

import math

SIM_HOURS_PER_TICK = 8.64
MU_KM3_S2 = {  # docs_physics s1; others: published values
    "sun": 1.32712440018e11, "earth": 398_600.4418, "moon": 4_904.8695, "mars": 42_828.37,
    "jupiter": 126_686_534.0, "mercury": 22_032.09, "venus": 324_859.0,
}


def solve_kepler_e(mean_anom_rad: float, ecc: float, iters: int = 30) -> float:
    m = math.remainder(mean_anom_rad, math.tau)
    e_anom = m if ecc < 0.8 else math.pi
    for _ in range(iters):
        f = e_anom - ecc * math.sin(e_anom) - m
        fp = 1.0 - ecc * math.cos(e_anom)
        delta = f / fp
        e_anom -= delta
        if abs(delta) < 1e-13:
            break
    return e_anom


def _rotate(elem: dict, xp: float, yp: float):
    inc = math.radians(elem["inclination_deg"])
    raan = math.radians(elem["lon_asc_node_deg"])
    argp = math.radians(elem["arg_periapsis_deg"])
    c_o, s_o = math.cos(raan), math.sin(raan)
    c_w, s_w = math.cos(argp), math.sin(argp)
    c_i, s_i = math.cos(inc), math.sin(inc)
    x = (c_o * c_w - s_o * s_w * c_i) * xp + (-c_o * s_w - s_o * c_w * c_i) * yp
    y = (s_o * c_w + c_o * s_w * c_i) * xp + (-s_o * s_w + c_o * c_w * c_i) * yp
    z = (s_w * s_i) * xp + (c_w * s_i) * yp
    return (x, y, z)


def local_state(elem: dict, t_hours: float, mu_parent: float | None = None):
    """Position (km) and velocity (km/s) relative to the parent body."""
    a = elem["semi_major_axis_km"]
    ecc = elem["eccentricity"]
    m = math.radians(elem["mean_anomaly_epoch_deg"]) + math.tau * (t_hours / elem["orbital_period_hours"])
    e_anom = solve_kepler_e(m, ecc)
    xp = a * (math.cos(e_anom) - ecc)
    yp = a * math.sqrt(max(0.0, 1.0 - ecc * ecc)) * math.sin(e_anom)
    pos = _rotate(elem, xp, yp)
    # velocity from the catalog period (n = 2 pi / T) so it is consistent with the position model
    n = math.tau / (elem["orbital_period_hours"] * 3600.0)
    r = a * (1.0 - ecc * math.cos(e_anom))
    e_dot = n * a / r
    vxp = -a * math.sin(e_anom) * e_dot
    vyp = a * math.sqrt(max(0.0, 1.0 - ecc * ecc)) * math.cos(e_anom) * e_dot
    vel = _rotate(elem, vxp, vyp)
    return pos, vel


def kepler_position_km(elem: dict, tick: float):
    """Cookbook-compatible: parent-frame position at a tick."""
    return local_state(elem, tick * SIM_HOURS_PER_TICK)[0]


class Ephemeris:
    """Hierarchical propagator over catalog['orbital_elements'] (each record has a 'parent')."""

    def __init__(self, orbital_elements: dict, bodies: list | None = None):
        self.el = orbital_elements
        self.mu = dict(MU_KM3_S2)
        for b in bodies or []:
            if b.get("mu_km3_s2"):
                self.mu[b["id"]] = b["mu_km3_s2"]

    def state(self, body: str, t_hours: float, frame: str = "sun"):
        """(pos_km, vel_kms) of `body` in the frame centred on `frame` (an ancestor, or 'sun')."""
        if body == frame:
            return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
        if body == "sun":
            p, v = self.state(frame, t_hours, "sun")
            return tuple(-x for x in p), tuple(-x for x in v)
        elem = self.el[body]
        parent = elem.get("parent", "sun")
        p, v = local_state(elem, t_hours, self.mu.get(parent))
        if parent == frame:
            return p, v
        pp, pv = self.state(parent, t_hours, "sun")
        hp = tuple(a + b for a, b in zip(p, pp))
        hv = tuple(a + b for a, b in zip(v, pv))
        if frame == "sun":
            return hp, hv
        fp, fv = self.state(frame, t_hours, "sun")
        return tuple(a - b for a, b in zip(hp, fp)), tuple(a - b for a, b in zip(hv, fv))

    def at_tick(self, body: str, tick: float, frame: str = "sun"):
        return self.state(body, tick * SIM_HOURS_PER_TICK, frame)

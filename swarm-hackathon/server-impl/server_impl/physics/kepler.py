"""3D J2000 Keplerian propagation (docs_physics §3, cookbook astrodynamics-workbench).

Documented: M(t) = M0 + 2*pi * t_hours / T_hours with t_hours = tick * 8.64;
Kepler's equation; perifocal coordinates; rotation by (inc, RAAN, argp);
hierarchical parent frames (Sun, Earth, Moon, EML1/2/4/5, SEL1/2, Mars, Jupiter).
`position_km` reproduces the cookbook's `kepler_position_km` exactly.

INVENTED: how Earth shells, lunar/planetary orbit nodes, surface nodes and
Lagrange points are placed for heliocentric composition. Orbit nodes are
treated as being at their parent body's centre (offset by sma along +x, which is
negligible at interplanetary scale); EML4/5 lead/trail the Moon by 60 deg; EML1/2
sit on the Earth-Moon line; SEL1/2 sit 1.5e6 km sunward/anti-sunward of Earth.
"""

from __future__ import annotations

import math

from ..data.bodies import BODY_ELEMENTS
from ..data.nodes import NODES_BY_ID
from .constants import SIM_HOURS_PER_TICK

Vec = tuple[float, float, float]


def solve_kepler(mean_anom_rad: float, ecc: float, iters: int = 30) -> float:
    """Eccentric anomaly E from M (Newton iteration, cookbook algorithm)."""
    m = math.remainder(mean_anom_rad, math.tau)
    e_anom = m if ecc < 0.8 else math.pi
    for _ in range(iters):
        f = e_anom - ecc * math.sin(e_anom) - m
        fp = 1.0 - ecc * math.cos(e_anom)
        delta = f / fp
        e_anom -= delta
        if abs(delta) < 1e-12:
            break
    return e_anom


def _rot(elem: dict, x_p: float, y_p: float) -> Vec:
    inc = math.radians(elem["inclination_deg"])
    raan = math.radians(elem["lon_asc_node_deg"])
    argp = math.radians(elem["arg_periapsis_deg"])
    cO, sO = math.cos(raan), math.sin(raan)
    cw, sw = math.cos(argp), math.sin(argp)
    ci, si = math.cos(inc), math.sin(inc)
    x = (cO * cw - sO * sw * ci) * x_p + (-cO * sw - sO * cw * ci) * y_p
    y = (sO * cw + cO * sw * ci) * x_p + (-sO * sw + cO * cw * ci) * y_p
    z = (sw * si) * x_p + (cw * si) * y_p
    return (x, y, z)


def _anomaly(elem: dict, t_hours: float) -> float:
    m0 = math.radians(elem["mean_anomaly_epoch_deg"])
    m = m0 + math.tau * (t_hours / elem["orbital_period_hours"])
    return solve_kepler(m, elem["eccentricity"])


def position_km(elem: dict, tick: float) -> Vec:
    """Parent-frame position (km) at `tick` (cookbook `kepler_position_km`)."""
    t_hours = tick * SIM_HOURS_PER_TICK
    a, ecc = elem["semi_major_axis_km"], elem["eccentricity"]
    e_anom = _anomaly(elem, t_hours)
    x_p = a * (math.cos(e_anom) - ecc)
    y_p = a * math.sqrt(max(0.0, 1.0 - ecc * ecc)) * math.sin(e_anom)
    return _rot(elem, x_p, y_p)


def _mu_parent(elem: dict) -> float:
    return BODY_ELEMENTS[elem["parent"]]["mu_km3_s2"]


def state_km(elem: dict, tick: float, mu: float | None = None) -> tuple[Vec, Vec]:
    """Parent-frame (r km, v km/s) at `tick`."""
    if mu is None:
        mu = _mu_parent(elem)
    t_hours = tick * SIM_HOURS_PER_TICK
    a, ecc = elem["semi_major_axis_km"], elem["eccentricity"]
    e_anom = _anomaly(elem, t_hours)
    cE, sE = math.cos(e_anom), math.sin(e_anom)
    sq = math.sqrt(max(0.0, 1.0 - ecc * ecc))
    x_p = a * (cE - ecc)
    y_p = a * sq * sE
    n = math.sqrt(mu / a**3)
    denom = 1.0 - ecc * cE
    vx_p = -a * n * sE / denom
    vy_p = a * n * sq * cE / denom
    return _rot(elem, x_p, y_p), _rot(elem, vx_p, vy_p)


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec, s: float) -> Vec:
    return (a[0] * s, a[1] * s, a[2] * s)


def _norm(a: Vec) -> float:
    return math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2)


def _body_helio(body_id: str, tick: float) -> tuple[Vec, Vec]:
    if body_id == "sun":
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
    elem = BODY_ELEMENTS[body_id]["orbital_elements"]
    r, v = state_km(elem, tick)
    pr, pv = _body_helio(elem["parent"], tick)
    return _add(pr, r), _add(pv, v)


_LAGRANGE_BODY = {"eml1": "earth", "eml2": "earth", "eml4": "earth", "eml5": "earth", "sel1": "earth", "sel2": "earth"}


def body_of(node_or_body_id: str) -> str:
    """Gravitating body a node belongs to ('earth' for Earth shells/spaceports, 'earth' for EML/SEL)."""
    if node_or_body_id in BODY_ELEMENTS:
        return node_or_body_id
    if node_or_body_id.startswith("earth"):
        return "earth"
    if node_or_body_id.startswith("site:"):
        return node_or_body_id.split(":")[1]
    node = NODES_BY_ID.get(node_or_body_id)
    if node is None:
        raise KeyError(node_or_body_id)
    b = node["body_id"]
    if b in _LAGRANGE_BODY:
        return _LAGRANGE_BODY[b]
    return b


def _lagrange_offset(lag: str, tick: float) -> tuple[Vec, Vec]:
    """Earth-centred offset of a Lagrange point (INVENTED placement)."""
    if lag.startswith("eml"):
        mr, mv = state_km(BODY_ELEMENTS["moon"]["orbital_elements"], tick)
        d = _norm(mr)
        if lag == "eml1":
            s = (d - 58_000.0) / d
            return _scale(mr, s), _scale(mv, s)
        if lag == "eml2":
            s = (d + 64_500.0) / d
            return _scale(mr, s), _scale(mv, s)
        ang = math.radians(60.0 if lag == "eml4" else -60.0)
        c, sn = math.cos(ang), math.sin(ang)
        rot = lambda p: (c * p[0] - sn * p[1], sn * p[0] + c * p[1], p[2])  # noqa: E731
        return rot(mr), rot(mv)
    # Sun-Earth L1/L2: along Sun-Earth line.
    er, ev = _body_helio("earth", tick)
    d = _norm(er)
    u = _scale(er, 1.0 / d)
    off = -1_500_000.0 if lag == "sel1" else 1_500_000.0
    vs = _scale(ev, off / d)  # co-rotating velocity offset
    return _scale(u, off), vs


def heliocentric_state_km(node_or_body_id: str, tick: float) -> tuple[Vec, Vec]:
    """Heliocentric ecliptic J2000 (r km, v km/s) of a body or node at `tick`."""
    if node_or_body_id in BODY_ELEMENTS:
        return _body_helio(node_or_body_id, tick)
    if node_or_body_id.startswith("earth") or node_or_body_id.startswith("site:earth"):
        return _body_helio("earth", tick)
    if node_or_body_id.startswith("site:"):
        return _body_helio(node_or_body_id.split(":")[1], tick)
    node = NODES_BY_ID[node_or_body_id]
    b = node["body_id"]
    if b in _LAGRANGE_BODY:
        er, ev = _body_helio("earth", tick)
        lr, lv = _lagrange_offset(b, tick)
        return _add(er, lr), _add(ev, lv)
    return _body_helio(b, tick)


def ecliptic_lon_deg(vec: Vec) -> float:
    return math.degrees(math.atan2(vec[1], vec[0])) % 360.0

"""Patched-conic Lambert transfers with caller-supplied tof_hours (docs_physics §3).

Documented: every orbital / inter-body launch_transit requires an explicit
tof_hours in 1.0..=200000.0; the server evaluates the 3D patched-conic Lambert
transfer at (depart_sim_hours, tof_hours) and computes ejection + capture burns
with the Oberth relation dv = sqrt(v_inf^2 + v_esc^2) - v_circ from a circular
parking orbit; transfer modes hohmann (alias lambert), fast_burn, low_energy.
The server never searches windows for you.

INVENTED (mock behaviour):
  * Same-system ring-to-ring transfers (Earth shells, EML/SEL points, lunar
    orbits) use a Hohmann + combined apoapsis plane change, because a "node"
    is a ring with free phasing. tof shorter than 0.5x the Hohmann time is
    infeasible (0.25x with fast_burn), faster-than-Hohmann costs scale as
    (t_h / tof)^0.5; low_energy needs tof >= 3x Hohmann and saves 12%.
  * Earth-system -> Moon uses a real Lambert arc around Earth from a parking
    point 175 deg behind the Moon's arrival position.
  * Interplanetary: heliocentric Lambert between parent bodies; moons of Mars /
    Jupiter add a crude "match the moon's orbital speed" leg.
  * Landing on an airless surface adds 1.15x the parking circular speed
    (gravity losses); on atmospheric bodies 0.10x (EDL handles the rest).
"""

from __future__ import annotations

import math

from ..data.bodies import BODY_ELEMENTS
from ..data.nodes import NODES_BY_ID
from . import kepler
from .constants import BODIES as PLANETARY, SIM_HOURS_PER_TICK

Vec = tuple[float, float, float]
TOF_MIN_H = 1.0
TOF_MAX_H = 200_000.0


# ---------------------------------------------------------------- vector utils
def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _norm(a: Vec) -> float:
    return math.sqrt(_dot(a, a))


def _stumpff_c(z: float) -> float:
    if z > 1e-8:
        return (1 - math.cos(math.sqrt(z))) / z
    if z < -1e-8:
        return (math.cosh(math.sqrt(-z)) - 1) / (-z)
    return 0.5 - z / 24.0


def _stumpff_s(z: float) -> float:
    if z > 1e-8:
        sz = math.sqrt(z)
        return (sz - math.sin(sz)) / sz**3
    if z < -1e-8:
        sz = math.sqrt(-z)
        return (math.sinh(sz) - sz) / sz**3
    return 1.0 / 6.0 - z / 120.0


class LambertError(ValueError):
    pass


def solve(r1: Vec, r2: Vec, tof_s: float, mu: float, prograde: bool = True) -> tuple[Vec, Vec]:
    """Zero-revolution universal-variable Lambert solver (Curtis Alg. 5.2, bisection on z).

    Units: km, s, km^3/s^2. Returns (v1, v2) in km/s.
    """
    if tof_s <= 0:
        raise LambertError("tof must be positive")
    r1n, r2n = _norm(r1), _norm(r2)
    cz = _cross(r1, r2)[2]
    cos_dth = max(-1.0, min(1.0, _dot(r1, r2) / (r1n * r2n)))
    dth = math.acos(cos_dth)
    if (prograde and cz < 0) or (not prograde and cz >= 0):
        dth = math.tau - dth
    if abs(math.sin(dth)) < 1e-9:
        # 0 / 180 deg geometry: transfer plane undefined; nudge r2 slightly out of plane.
        r2 = (r2[0], r2[1], r2[2] + 1e-4 * r2n)
        return solve(r1, r2, tof_s, mu, prograde)
    A = math.sin(dth) * math.sqrt(r1n * r2n / (1 - math.cos(dth)))

    def y(z: float) -> float:
        return r1n + r2n + A * (z * _stumpff_s(z) - 1) / math.sqrt(_stumpff_c(z))

    def F(z: float) -> float:
        yz = y(z)
        return (yz / _stumpff_c(z)) ** 1.5 * _stumpff_s(z) + A * math.sqrt(yz) - math.sqrt(mu) * tof_s

    hi = 4 * math.pi**2 - 1e-3
    lo = -4 * math.pi**2
    if A > 0:
        # y(z) increases with z; find the y=0 boundary and start just above it
        if y(lo) <= 0:
            a, b = lo, hi
            for _ in range(200):
                m = 0.5 * (a + b)
                if y(m) <= 0:
                    a = m
                else:
                    b = m
            lo = b
    else:
        n = 0
        while F(lo) > 0:
            lo *= 2.0
            n += 1
            if n > 60:
                raise LambertError("no solution (tof too short)")
    if F(lo) > 0:
        raise LambertError("no solution (tof too short)")
    if F(hi) < 0:
        raise LambertError("no zero-rev solution (tof too long for single revolution)")
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        ym = y(mid)
        if ym <= 0:
            if A > 0:
                lo = mid
            else:
                hi = mid
        elif F(mid) < 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-13:
            break
    z = 0.5 * (lo + hi)
    yz = y(z)
    f = 1 - yz / r1n
    g = A * math.sqrt(yz / mu)
    gdot = 1 - yz / r2n
    v1 = ((r2[0] - f * r1[0]) / g, (r2[1] - f * r1[1]) / g, (r2[2] - f * r1[2]) / g)
    v2 = ((gdot * r2[0] - r1[0]) / g, (gdot * r2[1] - r1[1]) / g, (gdot * r2[2] - r1[2]) / g)
    return v1, v2


# ---------------------------------------------------------------- burn helpers
def oberth_dv_kms(v_inf_kms: float, mu: float, r_p_km: float) -> float:
    """dv_oberth = sqrt(v_inf^2 + v_esc^2) - v_circ (docs_physics §3)."""
    v_circ = math.sqrt(mu / r_p_km)
    v_esc = math.sqrt(2.0) * v_circ
    return math.sqrt(v_inf_kms**2 + v_esc**2) - v_circ


def hohmann(mu: float, r1: float, r2: float, di_deg: float = 0.0) -> tuple[float, float, float]:
    """(dv_depart km/s, dv_arrive km/s incl. combined plane change, tof_s)."""
    a = 0.5 * (r1 + r2)
    v1c, v2c = math.sqrt(mu / r1), math.sqrt(mu / r2)
    vp = math.sqrt(mu * (2 / r1 - 1 / a))
    va = math.sqrt(mu * (2 / r2 - 1 / a))
    di = math.radians(abs(di_deg))
    if r2 >= r1:
        dv1 = abs(vp - v1c)
        dv2 = math.sqrt(max(0.0, va**2 + v2c**2 - 2 * va * v2c * math.cos(di)))
    else:
        # descending: do plane change at the high (departure) point
        dv1 = math.sqrt(max(0.0, v1c**2 + vp**2 - 2 * v1c * vp * math.cos(di)))
        dv2 = abs(va - v2c)
    return dv1, dv2, math.pi * math.sqrt(a**3 / mu)


# ---------------------------------------------------------------- node geometry
def _node(node_id: str) -> dict | None:
    return NODES_BY_ID.get(node_id)


def _system_of(node_id: str) -> str:
    """Body whose sphere of influence holds the node ('earth', 'mars', 'jupiter', 'belt_ceres', ...)."""
    b = kepler.body_of(node_id)
    if b == "moon":
        return "earth"
    el = BODY_ELEMENTS.get(b, {}).get("orbital_elements")
    if el and el["parent"] in ("mars", "jupiter"):
        return el["parent"]
    return b


def _orbit_radius_km(node_id: str) -> float:
    """Radius of the node's circular orbit about its own body (surfaces -> parking orbit)."""
    n = _node(node_id)
    body = kepler.body_of(node_id)
    radius = BODY_ELEMENTS[body]["radius_km"]
    if n is None:  # earth spaceport / site
        park = PLANETARY.get(body, {}).get("parking_alt_km", 100.0)
        return radius + park
    if n.get("semi_major_axis_km"):
        return float(n["semi_major_axis_km"])
    park = PLANETARY.get(body, {}).get("parking_alt_km")
    if park is None:
        park = max(10.0, 0.25 * radius)  # INVENTED for bodies outside the planetary table
    return radius + park


def _is_surface(node_id: str) -> bool:
    n = _node(node_id)
    if node_id.startswith("site:"):
        return True
    return bool(n and n["kind"] in ("surface", "asteroid_surface"))


def _landing_dv_kms(node_id: str) -> float:
    body = kepler.body_of(node_id)
    mu = BODY_ELEMENTS[body]["mu_km3_s2"]
    v_circ = math.sqrt(mu / _orbit_radius_km(node_id))
    atm = PLANETARY.get(body, {}).get("atm_top_km", 0.0)
    return v_circ * (0.10 if atm and atm > 0 else 1.15)


def _inc(node_id: str) -> float:
    n = _node(node_id)
    return float(n["inclination_deg"]) if n and n.get("inclination_deg") is not None else 0.0


def _ring_radius_in_system(node_id: str) -> float:
    """Radius from the system primary (Earth) for Earth-system ring transfers."""
    body = kepler.body_of(node_id)
    if body == "earth":
        return _orbit_radius_km(node_id)
    # moon nodes: measured from Earth at the Moon's distance
    return BODY_ELEMENTS["moon"]["orbital_elements"]["semi_major_axis_km"]


# ---------------------------------------------------------------- main entry
def transfer_cost(from_node: str, to_node: str, depart_tick: float, tof_hours: float,
                  transfer_mode: str = "hohmann") -> dict:
    """Evaluate a caller-specified transfer. Never optimises tof (docs: no server solvers)."""
    mode = "hohmann" if transfer_mode in (None, "lambert") else transfer_mode
    arrival_tick = depart_tick + math.ceil(tof_hours / SIM_HOURS_PER_TICK) if tof_hours else depart_tick
    out = {"feasible": False, "reason": None, "total_dv_ms": None, "departure_dv_ms": None, "arrival_dv_ms": None,
           "landing_dv_ms": 0.0, "v_inf_depart_kms": None, "v_inf_arrive_kms": None, "arrival_tick": int(arrival_tick),
           "transfer_mode": mode, "tof_hours": tof_hours, "method": None}
    if tof_hours is None or not (TOF_MIN_H <= tof_hours <= TOF_MAX_H):
        out["reason"] = f"tof_hours must be within {TOF_MIN_H}..={TOF_MAX_H}"
        return out
    if mode not in ("hohmann", "fast_burn", "low_energy"):
        out["reason"] = f"unknown transfer_mode {transfer_mode}"
        return out
    try:
        sys_a, sys_b = _system_of(from_node), _system_of(to_node)
    except KeyError as e:
        out["reason"] = f"unknown node {e.args[0]}"
        return out
    if from_node == to_node:
        out["reason"] = "origin equals destination"
        return out
    tof_s = tof_hours * 3600.0
    landing = _landing_dv_kms(to_node) if _is_surface(to_node) else 0.0
    ascent_from_surface = _landing_dv_kms(from_node) * (1.0 if _is_surface(from_node) and not from_node.startswith("earth") else 0.0)
    try:
        if sys_a == sys_b and sys_a == "earth" and not (
            (kepler.body_of(to_node) == "moon") ^ (kepler.body_of(from_node) == "moon")
        ):
            # Ring-to-ring inside one system (Earth shells & Lagrange, or Moon <-> Moon).
            if kepler.body_of(from_node) == "moon":
                mu = BODY_ELEMENTS["moon"]["mu_km3_s2"]
                r1, r2 = _orbit_radius_km(from_node), _orbit_radius_km(to_node)
            else:
                mu = BODY_ELEMENTS["earth"]["mu_km3_s2"]
                r1, r2 = _ring_radius_in_system(from_node), _ring_radius_in_system(to_node)
            dv1, dv2, t_h = hohmann(mu, r1, r2, _inc(to_node) - _inc(from_node))
            dv1, dv2, err = _apply_mode(mode, dv1, dv2, tof_s, t_h)
            if err:
                out["reason"] = err
                return out
            out.update(method="hohmann_ring", departure_dv_ms=dv1 * 1000, arrival_dv_ms=dv2 * 1000,
                       hohmann_tof_hours=t_h / 3600.0)
        elif sys_a == sys_b and sys_a == "earth":
            # Earth system <-> Moon: Lambert arc around Earth.
            dv1, dv2, vinf_a, vinf_b, err = _earth_moon(from_node, to_node, depart_tick, tof_s)
            if err:
                out["reason"] = err
                return out
            if mode == "low_energy":
                dv1, dv2 = dv1 * 0.88, dv2 * 0.88
            out.update(method="lambert_earth_moon", departure_dv_ms=dv1 * 1000, arrival_dv_ms=dv2 * 1000,
                       v_inf_depart_kms=vinf_a, v_inf_arrive_kms=vinf_b)
        elif sys_a == sys_b:
            # Same non-Earth system (e.g. Mars orbit <-> Phobos, Jupiter moons): Hohmann around primary.
            prim = sys_a
            mu = BODY_ELEMENTS[prim]["mu_km3_s2"]
            r1 = _primary_radius(from_node, prim)
            r2 = _primary_radius(to_node, prim)
            dv1, dv2, t_h = hohmann(mu, r1, r2, 0.0)
            dv1, dv2, err = _apply_mode(mode, dv1, dv2, tof_s, t_h)
            if err:
                out["reason"] = err
                return out
            out.update(method="hohmann_ring", departure_dv_ms=dv1 * 1000, arrival_dv_ms=dv2 * 1000,
                       hohmann_tof_hours=t_h / 3600.0)
        else:
            dv1, dv2, vinf_a, vinf_b, err = _interplanetary(from_node, to_node, sys_a, sys_b, depart_tick, tof_s)
            if err:
                out["reason"] = err
                return out
            if mode == "fast_burn":
                dv1, dv2 = dv1 * 1.0, dv2 * 1.0
            elif mode == "low_energy":
                dv1, dv2 = dv1 * 0.95, dv2 * 0.95
            out.update(method="lambert_heliocentric", departure_dv_ms=dv1 * 1000, arrival_dv_ms=dv2 * 1000,
                       v_inf_depart_kms=vinf_a, v_inf_arrive_kms=vinf_b)
    except LambertError as e:
        out["reason"] = f"lambert: {e}"
        return out
    out["landing_dv_ms"] = landing * 1000
    out["surface_ascent_dv_ms"] = ascent_from_surface * 1000
    out["total_dv_ms"] = out["departure_dv_ms"] + out["arrival_dv_ms"] + out["landing_dv_ms"] + out["surface_ascent_dv_ms"]
    out["feasible"] = True
    return out


def _apply_mode(mode: str, dv1: float, dv2: float, tof_s: float, t_h: float):
    min_frac = 0.25 if mode == "fast_burn" else 0.5
    if tof_s < min_frac * t_h:
        return dv1, dv2, f"tof_hours too short: minimum {min_frac * t_h / 3600.0:.2f} h for this transfer ({mode})"
    if mode == "low_energy":
        if tof_s < 3.0 * t_h:
            return dv1, dv2, f"low_energy requires tof_hours >= {3.0 * t_h / 3600.0:.2f}"
        return dv1 * 0.88, dv2 * 0.88, None
    if tof_s < t_h:
        k = math.sqrt(t_h / tof_s)
        return dv1 * k, dv2 * k, None
    return dv1, dv2, None


def _primary_radius(node_id: str, prim: str) -> float:
    body = kepler.body_of(node_id)
    if body == prim:
        return _orbit_radius_km(node_id)
    return BODY_ELEMENTS[body]["orbital_elements"]["semi_major_axis_km"]


def _earth_moon(from_node: str, to_node: str, depart_tick: float, tof_s: float):
    mu_e = BODY_ELEMENTS["earth"]["mu_km3_s2"]
    mu_m = BODY_ELEMENTS["moon"]["mu_km3_s2"]
    moon_el = BODY_ELEMENTS["moon"]["orbital_elements"]
    outbound = kepler.body_of(to_node) == "moon"
    earth_node = from_node if outbound else to_node
    moon_node = to_node if outbound else from_node
    r_ring = _ring_radius_in_system(earth_node)
    arr_tick = depart_tick + tof_s / 3600.0 / SIM_HOURS_PER_TICK
    if outbound:
        rm, vm = kepler.state_km(moon_el, arr_tick, mu_e)
    else:
        rm, vm = kepler.state_km(moon_el, depart_tick, mu_e)
    rmn = _norm(rm)
    # Departure/arrival point lies in the Moon's orbital plane, 175 deg from the Moon (INVENTED geometry).
    h = _cross(rm, vm)
    hn = _norm(h)
    u = (rm[0] / rmn, rm[1] / rmn, rm[2] / rmn)
    hh = (h[0] / hn, h[1] / hn, h[2] / hn)
    pdir = _cross(hh, u)
    th = math.radians(-175.0 if outbound else 175.0)
    d = tuple(math.cos(th) * u[i] + math.sin(th) * pdir[i] for i in range(3))
    t_hat = tuple(-math.sin(th) * u[i] + math.cos(th) * pdir[i] for i in range(3))
    r_e = (r_ring * d[0], r_ring * d[1], r_ring * d[2])
    try:
        if outbound:
            v1, v2 = solve(r_e, rm, tof_s, mu_e)
            r_start, v_start, v_end, v_target = r_e, v1, v2, vm
        else:
            v1, v2 = solve(rm, r_e, tof_s, mu_e)
            r_start, v_start, v_end, v_target = rm, v1, v2, None
    except LambertError as e:
        return 0, 0, None, None, str(e)
    vc = math.sqrt(mu_e / r_ring)
    v_ring = (vc * t_hat[0], vc * t_hat[1], vc * t_hat[2])
    r_moon_park = _orbit_radius_km(moon_node)
    if outbound:
        dv_dep = _norm(_sub(v_start, v_ring))
        vinf_m = _norm(_sub(v_end, v_target))
        dv_arr = oberth_dv_kms(vinf_m, mu_m, r_moon_park)
        vinf_e = None
    else:
        vinf_m = _norm(_sub(v_start, vm))
        dv_dep = oberth_dv_kms(vinf_m, mu_m, r_moon_park)
        dv_arr = _norm(_sub(v_end, v_ring))
        vinf_e = None
    _ = rmn
    return dv_dep, dv_arr, (vinf_m if not outbound else vinf_e), (vinf_m if outbound else vinf_e), None


def _helio_body(system: str) -> str:
    return system


def _interplanetary(from_node: str, to_node: str, sys_a: str, sys_b: str, depart_tick: float, tof_s: float):
    mu_sun = BODY_ELEMENTS["sun"]["mu_km3_s2"]
    arr_tick = depart_tick + tof_s / 3600.0 / SIM_HOURS_PER_TICK
    ra, va = kepler.heliocentric_state_km(sys_a, depart_tick)
    rb, vb = kepler.heliocentric_state_km(sys_b, arr_tick)
    try:
        v1, v2 = solve(ra, rb, tof_s, mu_sun)
    except LambertError as e:
        return 0, 0, None, None, str(e)
    vinf_a = _norm(_sub(v1, va))
    vinf_b = _norm(_sub(v2, vb))
    dv_dep = _escape_from(from_node, sys_a, vinf_a)
    dv_arr = _escape_from(to_node, sys_b, vinf_b)
    return dv_dep, dv_arr, vinf_a, vinf_b, None


def _escape_from(node_id: str, system: str, vinf: float) -> float:
    """Oberth burn between the node's parking orbit and a hyperbola with excess speed vinf."""
    body = kepler.body_of(node_id)
    if body == "moon":  # moon nodes leaving the Earth system: Oberth at Earth via lunar parking (crude)
        body = "earth"
    if body == system:
        mu = BODY_ELEMENTS[body]["mu_km3_s2"]
        return oberth_dv_kms(vinf, mu, _orbit_radius_km(node_id))
    # moon of Mars / Jupiter: hyperbola at the moon's orbital radius, then capture at the moon (INVENTED)
    mu_p = BODY_ELEMENTS[system]["mu_km3_s2"]
    a_moon = BODY_ELEMENTS[body]["orbital_elements"]["semi_major_axis_km"]
    v_hyp = math.sqrt(vinf**2 + 2 * mu_p / a_moon)
    v_moon = math.sqrt(mu_p / a_moon)
    vinf_moon = abs(v_hyp - v_moon)
    mu_m = BODY_ELEMENTS[body]["mu_km3_s2"]
    return oberth_dv_kms(vinf_moon, mu_m, _orbit_radius_km(node_id))

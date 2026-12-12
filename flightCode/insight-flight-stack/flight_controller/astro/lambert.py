"""Universal-variable Lambert solver (Curtis, Orbital Mechanics for Engineering Students, Algorithm 5.2).

lambert(r1, r2, tof_s, mu, prograde=True) -> (v1, v2) in the units of r and mu (km, km^3/s^2 -> km/s).
Single revolution only, which is what launch_transit's patched-conic evaluation needs.
"""
from __future__ import annotations

import math


def _stumpff_c(z: float) -> float:
    if z > 1e-8:
        return (1 - math.cos(math.sqrt(z))) / z
    if z < -1e-8:
        return (math.cosh(math.sqrt(-z)) - 1) / (-z)
    return 0.5 - z / 24.0


def _stumpff_s(z: float) -> float:
    if z > 1e-8:
        s = math.sqrt(z)
        return (s - math.sin(s)) / s ** 3
    if z < -1e-8:
        s = math.sqrt(-z)
        return (math.sinh(s) - s) / s ** 3
    return 1.0 / 6.0 - z / 120.0


def _norm(v):
    return math.sqrt(sum(x * x for x in v))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


class LambertError(ValueError):
    pass


def lambert(r1, r2, tof_s: float, mu: float, prograde: bool = True):
    if tof_s <= 0:
        raise LambertError("time of flight must be > 0")
    n1, n2 = _norm(r1), _norm(r2)
    cos_dth = max(-1.0, min(1.0, sum(a * b for a, b in zip(r1, r2)) / (n1 * n2)))
    dth = math.acos(cos_dth)
    cz = _cross(r1, r2)[2]
    if (prograde and cz < 0) or (not prograde and cz >= 0):
        dth = math.tau - dth
    a_c = math.sin(dth) * math.sqrt(n1 * n2 / (1 - math.cos(dth)))
    if abs(a_c) < 1e-12:
        raise LambertError("transfer angle of 0 or 180 deg is degenerate")

    def y(z):
        return n1 + n2 + a_c * (z * _stumpff_s(z) - 1) / math.sqrt(_stumpff_c(z))

    def f(z):
        yz = y(z)
        if yz < 0:
            return None
        return (yz / _stumpff_c(z)) ** 1.5 * _stumpff_s(z) + a_c * math.sqrt(yz) - math.sqrt(mu) * tof_s

    # bracket z: start low enough that y(z) >= 0, then bisect/secant on f(z) = 0 (f is increasing in z)
    lo, hi = -4 * math.pi ** 2, 4 * math.pi ** 2 * 0.999
    while y(lo) < 0:
        lo = lo / 2 + 1e-3
    flo, fhi = f(lo), f(hi)
    while flo is None:
        lo += 0.1
        flo = f(lo)
    if fhi is None or flo * fhi > 0:
        raise LambertError("no single-revolution solution for this geometry/time of flight")
    z = 0.0
    for _ in range(200):
        z = 0.5 * (lo + hi)
        fz = f(z)
        if fz is None:
            lo = z
            continue
        if abs(fz) < 1e-9 * max(1.0, math.sqrt(mu) * tof_s):
            break
        if fz * flo > 0:
            lo, flo = z, fz
        else:
            hi = z
    yz = y(z)
    fl = 1 - yz / n1
    g = a_c * math.sqrt(yz / mu)
    gd = 1 - yz / n2
    v1 = tuple((b - fl * a) / g for a, b in zip(r1, r2))
    v2 = tuple((gd * b - a) / g for a, b in zip(r1, r2))
    return v1, v2

#!/usr/bin/env python3
"""Porkchop scans that pick tof_hours for launch_transit (docs_actions s4.5: orbital / inter-body transfers
need a caller-computed tof_hours; docs_physics s3: patched-conic Lambert + Oberth burns).

    python3 -m astro.porkchop corridor --catalog .local/catalog.json --shell leo_return
    python3 -m astro.porkchop moon --catalog .local/catalog.json --tick 1200
    python3 -m astro.porkchop mars --catalog .local/catalog.json --tick 1200 --window 400
    (--url http://localhost:8100 fetches /v1/catalog instead of --catalog)

Burn model (docs_physics s3): from a circular parking orbit r_p,
    dv_oberth = sqrt(v_inf^2 + 2 mu / r_p) - sqrt(mu / r_p)
applied at departure (Earth LEO) and arrival (capture into the destination's parking orbit).

Earth->Moon is solved geocentric: r1 on the LEO circle opposite the Moon's arrival position (rotated 1 deg off
the degenerate 180 deg geometry), r2 = Moon at arrival, mu = Earth; arrival v_inf = |v2 - v_moon|.
Earth->Mars is heliocentric between the planet centres. ASSUMED: the server's patched-conic evaluation is
close enough to this that the tof with the lowest total dv here is also cheap there; confirm on one transit.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from astro.azimuth import corridor_table  # noqa: E402
from astro.kepler import MU_KM3_S2, SIM_HOURS_PER_TICK, Ephemeris  # noqa: E402
from astro.lambert import LambertError, lambert  # noqa: E402

R_LEO_KM = 6_778.0
R_LLO_KM = 1_737.4 + 100.0        # moon parking altitude 100 km (docs_physics s4 table)
R_LMO_KM = 3_389.5 + 250.0        # mars parking altitude 250 km


def oberth(v_inf: float, mu: float, r_p: float) -> float:
    return math.sqrt(v_inf * v_inf + 2 * mu / r_p) - math.sqrt(mu / r_p)


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _norm(v):
    return math.sqrt(sum(x * x for x in v))


def _rotz(v, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (c * v[0] - s * v[1], s * v[0] + c * v[1], v[2])


def earth_moon(eph: Ephemeris, tick: float, tof_hours: float) -> dict:
    t_arr = (tick * SIM_HOURS_PER_TICK) + tof_hours
    rm, vm = eph.state("moon", t_arr, "earth")
    u = tuple(-x / _norm(rm) for x in rm)
    r1 = tuple(R_LEO_KM * x for x in _rotz(u, 1.0))
    mu_e = eph.mu.get("earth", MU_KM3_S2["earth"])
    v1, v2 = lambert(r1, rm, tof_hours * 3600.0, mu_e)
    v_circ = math.sqrt(mu_e / R_LEO_KM)
    dv_dep = abs(_norm(v1) - v_circ)           # tangential burn from circular LEO
    v_inf_arr = _norm(_sub(v2, vm))
    dv_arr = oberth(v_inf_arr, eph.mu.get("moon", MU_KM3_S2["moon"]), R_LLO_KM)
    return {"depart_tick": tick, "tof_hours": tof_hours, "dv_depart_kms": dv_dep, "v_inf_arrive_kms": v_inf_arr,
            "dv_arrive_kms": dv_arr, "dv_total_kms": dv_dep + dv_arr}


def earth_mars(eph: Ephemeris, tick: float, tof_hours: float) -> dict:
    t_dep = tick * SIM_HOURS_PER_TICK
    re_, ve = eph.state("earth", t_dep, "sun")
    rm, vm = eph.state("mars", t_dep + tof_hours, "sun")
    v1, v2 = lambert(re_, rm, tof_hours * 3600.0, eph.mu.get("sun", MU_KM3_S2["sun"]))
    vi_d = _norm(_sub(v1, ve))
    vi_a = _norm(_sub(v2, vm))
    dv_d = oberth(vi_d, eph.mu.get("earth", MU_KM3_S2["earth"]), R_LEO_KM)
    dv_a = oberth(vi_a, eph.mu.get("mars", MU_KM3_S2["mars"]), R_LMO_KM)
    return {"depart_tick": tick, "tof_hours": tof_hours, "v_inf_depart_kms": vi_d, "v_inf_arrive_kms": vi_a,
            "dv_depart_kms": dv_d, "dv_arrive_kms": dv_a, "dv_total_kms": dv_d + dv_a}


def scan(fn, eph, ticks, tofs) -> dict:
    grid, best = [], None
    for tk in ticks:
        row = []
        for tof in tofs:
            try:
                r = fn(eph, tk, tof)
            except (LambertError, ValueError, ZeroDivisionError):
                row.append(None)
                continue
            row.append(round(r["dv_total_kms"], 4))
            if best is None or r["dv_total_kms"] < best["dv_total_kms"]:
                best = r
        grid.append(row)
    return {"best": best, "ticks": list(ticks), "tofs_hours": list(tofs), "dv_total_kms": grid}


def best_moon(eph, tick, tofs=None):
    tofs = tofs or [float(h) for h in range(60, 241, 4)]
    return scan(earth_moon, eph, [tick], tofs)


def best_mars(eph, tick, window_ticks=600, step_ticks=10, tofs=None):
    tofs = tofs or [float(h) for h in range(2400, 9601, 240)]
    ticks = list(range(int(tick), int(tick) + window_ticks + 1, step_ticks))
    return scan(earth_mars, eph, ticks, tofs)


def load_catalog(path: str | None, url: str | None) -> dict:
    if path and Path(path).exists():
        return json.loads(Path(path).read_text())
    if url:
        with urllib.request.urlopen(f"{url.rstrip('/')}/v1/catalog", timeout=30) as r:
            cat = json.load(r)
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(json.dumps(cat))
        return cat
    raise SystemExit("need --catalog FILE or --url SERVER")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["corridor", "moon", "mars"])
    ap.add_argument("--catalog", default=".local/catalog.json")
    ap.add_argument("--url")
    ap.add_argument("--tick", type=float, default=0.0)
    ap.add_argument("--window", type=int, default=600, help="mars: departure ticks to scan")
    ap.add_argument("--shell", default="leo_return")
    ap.add_argument("--full", action="store_true", help="print the whole grid")
    a = ap.parse_args(argv)
    cat = load_catalog(a.catalog, a.url)
    if a.what == "corridor":
        rows = corridor_table(cat, a.shell)
        print(f"{'spaceport':28} {'lat':>7} {'corridor':>13} {'az':>8} {'inc':>7} {'dv_plane':>9} {'v_rot':>7} direct")
        for r in rows:
            print(f"{r['spaceport_id']:28} {r['lat_deg']:7.2f} {str(r['corridor']):>13} {r['azimuth_deg']:8.2f} "
                  f"{r['inc_achieved_deg']:7.2f} {r['dv_plane_ms']:9.1f} {r['v_rot_ms']:7.1f} {r['direct']}")
        return 0
    eph = Ephemeris(cat["orbital_elements"], cat.get("bodies"))
    res = best_moon(eph, a.tick) if a.what == "moon" else best_mars(eph, a.tick, a.window)
    out = res if a.full else {"best": res["best"]}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Ascent + booster sweep at every spaceport's best reachable LEO shell (catalog lat/elev/corridor).

    python3 playbook/spaceport_sweep.py --catalog <catalog.json> [--seeds 8] > out.txt
Uses team-sample's twin; payloads 0 and 13.5 t; shears 0 and 25 m/s.
"""
import argparse, json, math, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent / "team-sample"
sys.path.insert(0, str(ROOT))
import os; os.chdir(ROOT)
from astro.azimuth import solve_corridor
from sim.ascent_sweep import sweep



def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--catalog", required=True); ap.add_argument("--seeds", type=int, default=8)
    a = ap.parse_args()
    cat = json.load(open(a.catalog))
    shells = {s["id"]: s for s in cat["earth_orbital_shells"]}
    bad = []
    for sp in cat["earth_spaceports"]:
        best = None
        for sid in ("leo_return", "leo_equatorial", "leo_freeflyer", "sso_polar"):
            sh = shells[sid]
            cor = solve_corridor(sp, sh["inclination_deg"], math.sqrt(398600.4418 / sh["semi_major_axis_km"]) * 1000)
            key = (cor["dv_plane_ms"], sid != "leo_return")
            if best is None or key < best[0]:
                best = (key, sid, cor)
        _, sid, cor = best
        r = sweep(seeds=a.seeds, payloads=(0.0, 13.5), shears=(0.0, 25.0), lat=sp["lat_deg"], az=cor["azimuth_deg"],
                  elev=sp.get("elevation_m", 0.0))
        ok = r["orbit_ok"] == r["runs"] and r.get("booster_rate", 0) >= 0.95
        line = (f"{'OK ' if ok else 'BAD'} {sp['id']:28s} lat {sp['lat_deg']:7.2f} elev {sp.get('elevation_m',0):6.0f} -> {sid:14s} "
                f"az {cor['azimuth_deg']:7.2f} dv_plane {cor['dv_plane_ms']:7.1f}  orbit {r['orbit_ok']}/{r['runs']} "
                f"booster {r.get('booster_rate', 0):.2f}  upper_fuel_min {r.get('upper_fuel_left_t', {}).get('min')}")
        print(line, flush=True)
        if not ok:
            bad.append((sp["id"], r.get("failures", [])[:3], r.get("booster_failures", [])[:3]))
    print("BAD:", json.dumps(bad, default=str)[:4000])


if __name__ == "__main__":
    main()

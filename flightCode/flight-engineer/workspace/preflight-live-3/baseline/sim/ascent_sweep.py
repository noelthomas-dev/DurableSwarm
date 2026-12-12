#!/usr/bin/env python3
"""Dispersion sweep for an ascent (+ optional booster) script on the local RK4 twin.

    python3 -m sim.ascent_sweep                                  # defaults: 60 seeds, Cape, az 45
    python3 -m sim.ascent_sweep --seeds 100 --payload 0 13.5 --shear 0 12 25 --json out.json
    python3 -m sim.ascent_sweep --lat 5.24 --az 90 --elev 10     # another spaceport

Each seed draws atm_disp in [0.985, 1.015], thrust_disp in [0.990, 1.010], wind_disp in [-1, 1]
(docs_physics s4.2). Every (seed, payload, shear) combination is one run. Exit code 0 only when every
ascent reaches orbit (and, with --booster, every booster lands).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sim.flight_twin import Dispersion, simulate_ascent  # noqa: E402
from sim.vm_exec import load_program  # noqa: E402


def _run(args):
    ascent_path, booster_path, seed, payload, shear, lat, az, elev = args
    prog = load_program(ascent_path)
    boost = load_program(booster_path) if booster_path else None
    r = simulate_ascent(prog, lat_deg=lat, azimuth_deg=az, elevation_m=elev, payload_t=payload,
                        live_wind_shear_ms=shear, disp=Dispersion.from_seed(seed), booster_program=boost)
    out = {"seed": seed, "payload_t": payload, "shear_ms": shear, "outcome": r.outcome, "diag": r.diagnostic,
           "apo_km": r.apoapsis_m / 1000 if r.apoapsis_m != float("inf") else None,
           "peri_km": r.periapsis_m / 1000, "peak_q_pa": r.peak_q_pa, "peak_g": r.peak_g,
           "fuel_left_t": r.propellant_remaining_t, "max_ops": r.max_ops_step, "t": r.t}
    if r.booster:
        out["booster"] = r.booster.outcome
        out["booster_diag"] = r.booster.diagnostic
        out["booster_peak_q_pa"] = r.booster.peak_q_pa
        out["booster_fuel_left_t"] = r.booster.propellant_remaining_t
    elif booster_path:
        out["booster"] = "not_run"
    return out


def sweep(ascent="flight_sw/ascent_v1.py", booster="flight_sw/booster_asds_v1.py", seeds=60,
          payloads=(0.0, 13.5), shears=(0.0, 18.0), lat=28.57, az=45.0, elev=3.0, workers=None) -> dict:
    jobs = [(str(ascent), str(booster) if booster else None, s, p, w, lat, az, elev)
            for s in range(1, seeds + 1) for p in payloads for w in shears]
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        runs = list(ex.map(_run, jobs, chunksize=4))
    ok = [r for r in runs if r["outcome"] == "orbit_achieved"]
    rep = {
        "script": str(ascent), "booster_script": str(booster) if booster else None,
        "site": {"lat_deg": lat, "azimuth_deg": az, "elevation_m": elev},
        "runs": len(runs), "orbit_ok": len(ok), "pass_rate": len(ok) / len(runs) if runs else 0.0,
        "wall_s": round(time.time() - t0, 1),
        "failures": [r for r in runs if r["outcome"] != "orbit_achieved"][:10],
    }
    if ok:
        rep["apoapsis_km"] = _stats([r["apo_km"] for r in ok])
        rep["periapsis_km"] = _stats([r["peri_km"] for r in ok])
        rep["peak_q_pa"] = _stats([r["peak_q_pa"] for r in runs])
        rep["peak_g"] = _stats([r["peak_g"] for r in runs])
        rep["upper_fuel_left_t"] = _stats([r["fuel_left_t"] for r in ok])
        rep["max_ops_per_step"] = max(r["max_ops"] for r in runs)
    if booster:
        landed = [r for r in ok if r.get("booster") == "landed"]
        rep["booster_landed"] = len(landed)
        rep["booster_rate"] = len(landed) / len(ok) if ok else 0.0
        rep["booster_failures"] = [{k: r[k] for k in ("seed", "payload_t", "shear_ms", "booster", "booster_diag")}
                                   for r in ok if r.get("booster") != "landed"][:10]
        if landed:
            rep["booster_peak_q_pa"] = _stats([r["booster_peak_q_pa"] for r in landed])
            rep["booster_fuel_left_t"] = _stats([r["booster_fuel_left_t"] for r in landed])
    rep["all_runs"] = runs
    return rep


def _stats(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"min": round(min(xs), 2), "median": round(statistics.median(xs), 2), "max": round(max(xs), 2)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ascent", default=str(ROOT / "flight_sw/ascent_v1.py"))
    ap.add_argument("--booster", default=str(ROOT / "flight_sw/booster_asds_v1.py"), help="'' to skip")
    ap.add_argument("--seeds", type=int, default=60)
    ap.add_argument("--payload", type=float, nargs="+", default=[0.0, 13.5])
    ap.add_argument("--shear", type=float, nargs="+", default=[0.0, 18.0])
    ap.add_argument("--lat", type=float, default=28.57)
    ap.add_argument("--az", type=float, default=45.0)
    ap.add_argument("--elev", type=float, default=3.0)
    ap.add_argument("--json", help="write the full report here")
    ap.add_argument("--require-booster", action="store_true", help="fail unless every booster lands")
    a = ap.parse_args(argv)
    rep = sweep(a.ascent, a.booster or None, a.seeds, a.payload, a.shear, a.lat, a.az, a.elev)
    brief = {k: v for k, v in rep.items() if k != "all_runs"}
    print(json.dumps(brief, indent=1))
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1))
    ok = rep["pass_rate"] == 1.0 and (not a.require_booster or rep.get("booster_rate", 0) == 1.0)
    print(f"{'PASS' if ok else 'FAIL'}: {rep['orbit_ok']}/{rep['runs']} orbit"
          + (f", {rep.get('booster_landed', 0)}/{rep['orbit_ok']} booster landed" if a.booster else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

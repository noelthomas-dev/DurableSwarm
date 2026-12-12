#!/usr/bin/env python3
"""Design + tune a heavier lifter on the local RK4 twin (same physics as the server's flight stand, per the docs).

    python3 playbook/lifter_tune.py --payload 30 --configs 160 --out playbook/lifter_tune.json

For each candidate vehicle (S1 methalox, S2 hydrolox within the documented StageSpec limits) it random-searches the
flight-program constants (ascent_v1 + booster_asds_v1, by text substitution) and scores each setting on orbit +
booster landing at the target payload across seeds and wind shear at three latitudes. The winner is re-swept
(30 seeds x payload {0, P} x shear {0, 15, 30} x 3 latitudes) and written out as flight programs + a design JSON.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "team-sample"
sys.path.insert(0, str(ROOT))

ASC = (ROOT / "flight_sw/ascent_v1.py").read_text()
BOO = (ROOT / "flight_sw/booster_asds_v1.py").read_text()
SITES = [(28.57, 44.96, 3.0), (45.92, 63.14, 90.0), (5.24, 38.55, 10.0)]   # Cape, Baikonur, Kourou -> leo_return

ASC_KNOBS = {"S1_RESERVE_T": (30.0, 90.0), "KICK_PITCH": (82.0, 87.0), "IMPACT_MAX_M": (380000.0, 600000.0),
             "KICK_SPEED": (40.0, 80.0)}
BOO_KNOBS = {"ENTRY_ENGINES": (3, 7), "ENTRY_STOP_MS": (900.0, 1500.0), "ENTRY_TOP": (55000.0, 75000.0),
             "Q_GUARD_PA": (35000.0, 60000.0), "LAND_ENGINES": (1, 3), "BRAKE_FRAC": (0.5, 0.85)}


def subst(src: str, vals: dict) -> str:
    for k, v in vals.items():
        src = re.sub(rf"^{k} = [^\n#]*", f"{k} = {v!r}", src, count=1, flags=re.M)
    return src


def vehicle(s1p, n1, f1, s2p, n2, f2, cargo):
    from sim.flight_twin import STARTER_LIFTER
    from sim.physics import stage_dry_mass
    v = json.loads(json.dumps(STARTER_LIFTER))
    v["stages"][0].update(propellant_mass_t=s1p, engine_count=n1, thrust_per_engine_kn=f1,
                          dry_mass_t=stage_dry_mass("methalox", s1p, n1, f1, 16.0, True))
    v["stages"][1].update(propellant_mass_t=s2p, engine_count=n2, thrust_per_engine_kn=f2,
                          dry_mass_t=stage_dry_mass("hydrolox", s2p, n2, f2, 78.0, False))
    v["cargo_capacity_t"] = cargo
    return v


def run_one(args):
    asc_src, boo_src, veh, payload, seed, shear, site = args
    from sim.flight_twin import Dispersion, simulate_ascent
    from sim.vm_exec import load_program
    d = tempfile.mkdtemp()
    pa, pb = Path(d) / "a.py", Path(d) / "b.py"
    pa.write_text(asc_src)
    pb.write_text(boo_src)
    lat, az, elev = site
    try:
        r = simulate_ascent(load_program(str(pa)), veh, lat_deg=lat, azimuth_deg=az, elevation_m=elev, payload_t=payload,
                            live_wind_shear_ms=shear, disp=Dispersion.from_seed(seed), booster_program=load_program(str(pb)))
    except Exception as exc:   # noqa: BLE001
        return (False, False, repr(exc)[:80])
    return (r.outcome == "orbit_achieved", bool(r.booster and r.booster.outcome == "landed"),
            r.outcome if r.outcome != "orbit_achieved" else (r.booster.outcome if r.booster else "no-booster"))


def score(ex, asc_src, boo_src, veh, payloads, seeds, shears, sites):
    jobs = [(asc_src, boo_src, veh, p, s, w, st) for p in payloads for s in seeds for w in shears for st in sites]
    res = list(ex.map(run_one, jobs, chunksize=4))
    orb = sum(r[0] for r in res) / len(res)
    boo = sum(r[1] for r in res) / len(res)
    fails = {}
    for r in res:
        if not (r[0] and r[1]):
            fails[r[2]] = fails.get(r[2], 0) + 1
    return orb, boo, fails


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload", type=float, default=30.0)
    ap.add_argument("--configs", type=int, default=120)
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "lifter_tune.json"))
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    P = a.payload
    candidates = [  # (S1 prop, n1, F1 kN, S2 prop, n2, F2 kN): total S1 <= 26,000 kN, S2 <= 12,000 kN (StageSpec)
        (650.0, 13, 1250.0, 180.0, 3, 700.0),
        (650.0, 15, 1300.0, 200.0, 3, 800.0),
        (600.0, 13, 1250.0, 160.0, 3, 700.0),
    ]
    best = None
    with ProcessPoolExecutor() as ex:
        for cand in candidates:
            veh = vehicle(*cand, cargo=P + 2.0)
            cand_best = None
            for i in range(a.configs):
                av = {k: (round(rng.uniform(*r), 1)) for k, r in ASC_KNOBS.items()}
                bv = {k: (rng.randint(*r) if isinstance(r[0], int) else round(rng.uniform(*r), 2)) for k, r in BOO_KNOBS.items()}
                asc, boo = subst(ASC, av), subst(BOO, bv)
                orb, bst, fails = score(ex, asc, boo, veh, [P], [1, 2, 3], [0.0, 25.0], SITES[:2])
                key = (min(orb, bst), orb + bst)
                if cand_best is None or key > cand_best[0]:
                    cand_best = (key, av, bv, fails)
                    print(f"{cand} cfg {i}: orbit {orb:.2f} booster {bst:.2f} {fails}", flush=True)
                if key[0] >= 1.0:
                    break
            if best is None or cand_best[0] > best[0]:
                best = (cand_best[0], cand, cand_best[1], cand_best[2])
            if cand_best[0][0] >= 1.0:
                break
    key, cand, av, bv = best
    print("BEST", cand, av, bv, key)
    veh = vehicle(*cand, cargo=P + 2.0)
    asc, boo = subst(ASC, av), subst(BOO, bv)
    with ProcessPoolExecutor() as ex:
        orb, bst, fails = score(ex, asc, boo, veh, [0.0, P], list(range(1, 31)), [0.0, 15.0, 30.0], SITES)
    print(f"FULL SWEEP: orbit {orb:.3f} booster {bst:.3f} fails {fails}")
    outdir = Path(__file__).resolve().parent.parent / "team-sample"
    name = f"lifter{int(P + 2)}"
    (outdir / "flight_sw" / f"ascent_{name}.py").write_text(asc.replace("ascent_v1:", f"ascent_{name} (tuned by playbook/lifter_tune.py):", 1))
    (outdir / "flight_sw" / f"booster_{name}.py").write_text(boo.replace("booster_asds_v1:", f"booster_{name} (tuned by playbook/lifter_tune.py):", 1))
    s1p, n1, f1, s2p, n2, f2 = cand
    design = {"kind": "design_parametric_vehicle", "name": name, "frame": "frame_launcher",
              "stages": [{"name": "Booster-S1", "propellant": "methalox", "propellant_mass_t": s1p, "engine_count": n1,
                          "thrust_per_engine_kn": f1, "nozzle_expansion_ratio": 16.0, "reusable": True, "dry_mass_t": 0.0},
                         {"name": "Upper-S2", "propellant": "hydrolox", "propellant_mass_t": s2p, "engine_count": n2,
                          "thrust_per_engine_kn": f2, "nozzle_expansion_ratio": 78.0, "reusable": False, "dry_mass_t": 0.0}],
              "fairing": {"diameter_m": 4.8, "length_m": 12.5, "max_q_pa": 54000.0},
              "solar_area_m2": 14.0, "radiator_area_m2": 12.0, "cargo_capacity_t": P + 2.0}
    (outdir / "designs" / f"{name}.json").write_text(json.dumps(design, indent=1))
    Path(a.out).write_text(json.dumps({"vehicle": cand, "ascent": av, "booster": bv, "search_key": key,
                                       "full_sweep": {"orbit": orb, "booster": bst, "fails": fails}}, indent=1))
    print("wrote", name)


if __name__ == "__main__":
    main()

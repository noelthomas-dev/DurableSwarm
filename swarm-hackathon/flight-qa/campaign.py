#!/usr/bin/env python3
"""flight-qa campaign: qualify a step_site() controller (and a bus design) for autonomous survival in orbit.

    python3 campaign.py --controller site_fdir_v4.py                  # full campaign, gates, exit 0 = PASS
    python3 campaign.py --compare v1.py v3.py site_fdir_v4.py         # side-by-side table
    python3 campaign.py --controller X.py --design flown|plus_radiator|one_compute|... --parts 15.6
    python3 campaign.py --calibrate                                    # twin vs real match data

Layers (each must pass before money is spent):
  L1 static   : real-VM lint (tools/lint_vm.py rules incl. the real-server findings: no tuples/docstrings, etc.)
  L2 VM       : run under the real-VM semantics: op budget 2,400/tick, 16 KB mem, helpers get COPIES of args,
                '+' only on numbers, KeyError on missing keys, and a VmError LATCHES actuators at full power.
  L3 twin     : orbit_twin physics + fault catalogue x N seeds, NO ground contact for the whole run.
  L4 stand    : (paid, human-approved) $750 autonomy stand on the real server; compare its trace to L3.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import random

HERE = os.path.dirname(os.path.abspath(__file__))
TS = os.environ.get("FQA_TS", "/root/swarm-hackathon/.local/manual/ts-realvm")
sys.path.insert(0, TS)
sys.path.insert(0, HERE)
from sim.vm_exec import Program, VmError, VmCompileError, lint_source, mem_size  # noqa: E402
import orbit_twin as ot  # noqa: E402

DESIGNS = {
    "flown": ot.FLOWN_BUS,                                                  # what we flew (died)
    "plus_radiator": ot.FLOWN_BUS + ["radiator"],
    "plus_2_radiators": ot.FLOWN_BUS + ["radiator", "radiator"],
    "one_compute": ["frame_orbital", "compute_cluster", "solar_array", "solar_array", "radiator", "radiator"],
    "one_compute_battery": ["frame_orbital", "compute_cluster", "solar_array", "solar_array", "radiator", "radiator",
                            "battery_bank"],
}

GATES = {  # a controller+design passes only if EVERY scenario meets these over all seeds
    "survival_rate": 1.00,     # no wreck in any run
    "end_health_min": 0.60,    # with repair stock available
    "max_peak_k": 395.0,       # never enter runaway
    "min_low_k": 218.0,        # never freeze
    "vm_errors": 0,            # never crash on the real VM
    "max_ops": 2400,
    "max_mem_b": 16384,
}


class StrictProgram(Program):
    """team-sample Program + real-VM call semantics: helper functions receive deep COPIES of their arguments."""

    def __init__(self, source: str):
        super().__init__(source, "step_site", "site")
        import ast as _ast
        names = [n.name for n in _ast.parse(source).body if isinstance(n, _ast.FunctionDef) and n.name != "step_site"]
        for name in names:
            fn = self.ns[name]
            self.ns[name] = (lambda f: (lambda *a: f(*copy.deepcopy(a))))(fn)


def run_one(src: str, design: list, scen: str, seed: int, ticks: int, parts: float) -> dict:
    rng = random.Random(seed * 7919 + hash(scen) % 1000)
    spec = ot.scenarios(ticks)[scen](rng)
    site = ot.OrbitSite(ot.bus_from_modules(design), ot.Faults(scen, seed, ticks, spec), parts_t=parts)
    prog = StrictProgram(src)
    first_err = None
    max_mem = 0
    for _ in range(ticks):
        if site.dead:
            break
        site.begin_tick()
        tel = site.telem()
        try:
            cmd = prog.run(tel)
            err = None
            max_mem = max(max_mem, mem_size(prog.mem))
        except VmError as e:
            cmd, err = None, str(e)
            first_err = first_err or f"t{site.k}: {err}"
        site.step(cmd, err)
    return {"scenario": scen, "seed": seed, "survived": not site.dead, "end_health": round(site.health, 3),
            "peak_k": round(site.max_T, 1), "low_k": round(site.min_T, 1), "ticks_hot": site.ticks_hot,
            "pflop_ticks": round(site.pflop_ticks, 1), "vm_errors": site.vm_errors, "first_vm_error": first_err,
            "max_ops": prog.max_ops_call, "max_mem_b": max_mem, "parts_left": round(site.parts, 2),
            "ticks_run": site.k}


def campaign(src: str, design: str, seeds: int, ticks: int, parts: float, scen_names=None) -> dict:
    names = scen_names or list(ot.scenarios(ticks).keys())
    rows = [run_one(src, DESIGNS[design], s, seed, ticks, parts) for s in names for seed in range(seeds)]
    per = {}
    for s in names:
        rs = [r for r in rows if r["scenario"] == s]
        per[s] = {
            "runs": len(rs), "survival_rate": sum(r["survived"] for r in rs) / len(rs),
            "end_health_min": min(r["end_health"] for r in rs), "max_peak_k": max(r["peak_k"] for r in rs),
            "min_low_k": min(r["low_k"] for r in rs), "vm_errors": sum(r["vm_errors"] for r in rs),
            "max_ops": max(r["max_ops"] for r in rs), "max_mem_b": max(r["max_mem_b"] for r in rs),
            "pflop_per_tick": round(sum(r["pflop_ticks"] for r in rs) / sum(max(1, r["ticks_run"]) for r in rs), 2),
            "first_vm_error": next((r["first_vm_error"] for r in rs if r["first_vm_error"]), None),
        }
        g = per[s]
        g["pass"] = (g["survival_rate"] >= GATES["survival_rate"] and g["end_health_min"] >= GATES["end_health_min"]
                     and g["max_peak_k"] <= GATES["max_peak_k"] and g["min_low_k"] >= GATES["min_low_k"]
                     and g["vm_errors"] <= GATES["vm_errors"] and g["max_ops"] <= GATES["max_ops"]
                     and g["max_mem_b"] <= GATES["max_mem_b"])
    return {"design": design, "seeds": seeds, "ticks": ticks, "parts_t": parts, "scenarios": per,
            "pass": all(v["pass"] for v in per.values()),
            "revenue_pflop_per_tick": round(sum(v["pflop_per_tick"] for v in per.values()) / len(per), 2)}


def static_layer(src: str) -> list:
    return lint_source(src, "step_site")


def calibrate() -> list:
    """Twin vs the real match. Each check is a number we measured on the real server."""
    bus = ot.bus_from_modules(ot.FLOWN_BUS)
    out = []

    def settle(spec, duty, mode, n=30):
        s = ot.OrbitSite(bus, ot.Faults("cal", 1, n, spec))
        rep = []
        for _ in range(n):
            s.begin_tick()
            s.step({"enabled": True, "duty_cycle": duty, "coolant_loop": mode}, None)
            rep.append(s.T_report)
        return s, rep

    s, rep = settle({}, 1.0, "dual")
    out.append(("fresh bus, full duty: sunlit reading", max(rep[-4:]), (329.0, 336.0), "REAL 330.5-332.8 K"))
    out.append(("fresh bus, full duty: umbra reading", min(rep[-4:]), (266.0, 272.0), "REAL 268-269 K"))
    s, rep = settle({"leaks": {"a": 0}}, 1.0, "dual")
    out.append(("loop-A leak, dual, full duty", max(rep[-4:]), (352.0, 380.0), "REAL 355-375 K (leak era)"))
    s, rep = settle({"leaks": {"a": 0, "b": 0}}, 0.0, "dual")
    out.append(("both loops lost, duty 0 -> runaway", s.max_T, (395.0, 2000.0), "REAL buses 5/6 fried at duty 0"))
    s, rep = settle({}, 0.0, "dual", 100)
    out.append(("wear only, 100 ticks, no repair: health", s.health, (0.40, 0.50), "REAL ~0.0055/tick wear"))
    return [{"check": c, "twin": round(v, 3), "accept": rng, "reference": ref, "ok": rng[0] <= v <= rng[1]}
            for c, v, rng, ref in out]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--controller")
    ap.add_argument("--compare", nargs="+")
    ap.add_argument("--design", default="flown")
    ap.add_argument("--designs", nargs="+")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--ticks", type=int, default=200)
    ap.add_argument("--parts", type=float, default=15.6, help="t of structural_parts co-located (leo_return stock)")
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    report = {}
    if a.calibrate or not (a.controller or a.compare):
        cal = calibrate()
        report["calibration"] = cal
        print("CALIBRATION (twin vs real match)")
        for c in cal:
            print("  %-4s %-42s twin=%-8s accept=%s  %s" % ("OK" if c["ok"] else "FAIL", c["check"], c["twin"], c["accept"], c["reference"]))
    ctrls = a.compare or ([a.controller] if a.controller else [])
    designs = a.designs or [a.design]
    ok_all = True
    for path in ctrls:
        src = open(path).read()
        errs = static_layer(src)
        print(f"\n=== {os.path.basename(path)}  L1 lint: {'OK' if not errs else errs}")
        if errs:
            ok_all = False
            continue
        for d in designs:
            res = campaign(src, d, a.seeds, a.ticks, a.parts)
            report[f"{os.path.basename(path)}@{d}"] = res
            ok_all &= res["pass"]
            print(f"--- design={d} seeds={a.seeds} ticks={a.ticks} parts={a.parts}t  => {'PASS' if res['pass'] else 'FAIL'}"
                  f"   mean revenue {res['revenue_pflop_per_tick']} PFLOP/tick")
            for s, g in res["scenarios"].items():
                print("  %-4s %-24s surv=%4.0f%% endH_min=%.2f peak=%5.1fK low=%5.1fK vmErr=%d ops=%d mem=%dB pflop/t=%.2f %s"
                      % ("PASS" if g["pass"] else "FAIL", s, 100 * g["survival_rate"], g["end_health_min"], g["max_peak_k"],
                         g["min_low_k"], g["vm_errors"], g["max_ops"], g["max_mem_b"], g["pflop_per_tick"],
                         ("err: " + g["first_vm_error"][:70]) if g["first_vm_error"] else ""))
    if a.json:
        json.dump(report, open(a.json, "w"), indent=1)
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Local step_site() twin for the ops-console safety template (SIMULATED, $0, never touches the server).

Physics loop is adapted from team-sample/sim/site_twin.py (same doc-derived thermal/power/cryo surrogate and
ASSUMED rig); the VM executor is team-sample/sim/vm_exec.py (imported read-only, op + mem budgets enforced).
Added here: comms_loss and flare_blackout scenarios, link_tier in telem (SIM-ONLY hint: the real step_site
telem has in_conjunction but no link_tier), a per-tick generator for the blackout drill, and mem/log access.

    python3 onboard/twin.py                      # template self-test across lunar_night, cme_storm, comms_loss, ...
    python3 onboard/twin.py --scenario flare_blackout --trace
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
TEAM = Path("/root/swarm-hackathon/team-sample")
if str(TEAM) not in sys.path:
    sys.path.insert(0, str(TEAM))

from sim.vm_exec import Program, VmError  # noqa: E402  (team-sample, read-only)
import gen  # noqa: E402

STAND_SCENARIOS = ["lunar_night", "cme_storm", "cryo_boiloff", "silica_glaze", "high_heat", "kessler_debris",
                   "orbital_conjunction"]
EXTRA = ["comms_loss", "flare_blackout"]
RIG = dict(solar_kw=60.0, battery_cap_kwh=2400.0, base_draw_kw=0.5, full_duty_draw_kw=40.0, heat_frac=0.85,
           rad_cap_kw=60.0, mli_proxy=5.0, heat_cap_kwh_per_k=10.0)   # ASSUMED rig (as team-sample)
T_BOIL = {"lox": 90.2, "lh2": 20.3, "lch4": 111.6}


def scenario_env(name: str, ticks: int) -> list[dict]:
    env = []
    for k in range(ticks):
        e = dict(flux=1.0, t_sink=250.0, t_env=250.0, flare=False, cme_eta=-1.0, sel=False, seu=0, risk=0.0,
                 leak_kpa=2.0, dust=0.02, glaze=0.0, solar_heat_kw=6.0, conj=False, link="high_gain_pass")
        if name == "lunar_night":
            night = 8 <= k < 8 + 41
            e.update(flux=0.0 if night else 1.0, t_sink=40.0 if night else 250.0, t_env=95.0 if night else 250.0,
                     solar_heat_kw=0.0 if night else 6.0)
            e["to_change"] = (8 + 41 - k) if night else ((8 - k) if k < 8 else 99)
            e["sel"] = (k == 20)
        elif name == "cme_storm":
            e["cme_eta"] = float(30 - k) if k < 30 else -1.0
            e["flare"] = 30 <= k < 36
            e["sel"] = k in (31, 33)
            e["seu"] = 3 if 30 <= k < 40 else 0
        elif name == "cryo_boiloff":
            e["leak_kpa"] = 9.0
            e["solar_heat_kw"] = 12.0
        elif name == "silica_glaze":
            e["glaze"] = min(2.0, 0.05 * k)
            e["dust"] = min(0.4, 0.01 * k)
        elif name == "high_heat":
            e.update(t_sink=330.0, t_env=380.0, solar_heat_kw=30.0)
        elif name in ("kessler_debris", "orbital_conjunction"):
            e["risk"] = 2.5 if k % 9 == 4 else 0.3
            e["sel"] = name == "kessler_debris" and k == 15
        elif name == "comms_loss":          # solar conjunction blackout ticks 10..24, plus a dusk
            if 10 <= k < 25:
                e.update(conj=True, link="occluded_blackout")
            if 14 <= k < 30:
                e.update(flux=0.0, t_sink=60.0, t_env=110.0, solar_heat_kw=0.0)
        elif name == "flare_blackout":      # the drill: CME warning, flare, contact lost, night, recovery
            e["cme_eta"] = float(6 - k) if 2 <= k < 6 else -1.0
            e["flare"] = 6 <= k < 10
            e["sel"] = k == 7
            e["seu"] = 2 if 6 <= k < 10 else 0
            if 6 <= k < 14:
                e.update(link="occluded_blackout", conj=True)
            elif 4 <= k < 6 or 14 <= k < 16:
                e["link"] = "low_rate_beacon"
            if 5 <= k < 14:
                e.update(flux=0.0, t_sink=60.0, t_env=110.0, solar_heat_kw=0.0)
        e.setdefault("to_change", 99)
        env.append(e)
    return env


class Twin:
    """Stateful per-tick twin, so the drill can advance one tick at a time."""

    def __init__(self, program: Program, scenario: str, ticks: int = 72, seed: int = 42, start_batt: float = 0.85):
        self.p = program
        self.env = scenario_env(scenario, ticks)
        self.rng = random.Random(seed)
        self.k = 0
        self.s = dict(t_bus=285.0, batt=start_batt, health=1.0, latched=False,
                      ull={"lox": 160.0, "lh2": 170.0, "lch4": 150.0},
                      fuel={"lox": 40.0, "lh2": 6.0, "lch4": 10.0}, glaze=0.0, dust=0.02, seu=0)
        self.last = {"duty_cycle": 1.0, "heater_kw": 0.0, "cryocooler_kw": 0.0}
        self.min_h = 1.0
        self.faults: list[str] = []

    def done(self) -> bool:
        return self.k >= len(self.env)

    def step(self) -> dict:
        k, e, s = self.k, self.env[self.k], self.s
        if e["sel"]:
            s["latched"] = True
        s["seu"] += e["seu"]
        s["dust"] = max(s["dust"], e["dust"])
        s["glaze"] = max(s["glaze"], e["glaze"])
        gen_kw = RIG["solar_kw"] * e["flux"] * (1.0 - s["dust"])
        telem = {
            "tick": k, "node_id": "SIM_site", "in_transit": False, "solar_flux": e["flux"],
            "ticks_to_lighting_change": e["to_change"], "env_temp_k": e["t_env"], "ambient_temp_k": e["t_env"],
            "bus_temp_k": s["t_bus"], "solar_gen_kw": gen_kw, "nuclear_gen_kw": 0.0,
            "base_draw_kw": RIG["base_draw_kw"], "recipe_energy_mult": 1.0,
            "full_duty_draw_kw": RIG["full_duty_draw_kw"], "heat_gen_kw": 0.0, "heat_reject_kw": 0.0,
            "battery_kwh": s["batt"] * RIG["battery_cap_kwh"], "battery_cap_kwh": RIG["battery_cap_kwh"],
            "battery_pct": s["batt"], "last_power_ratio": 1.0, "last_thermal_ratio": 1.0, "loop_a_kpa": 210.0,
            "loop_b_kpa": 210.0, "coolant_loop_cmd": "dual", "heater_kw_cmd": self.last.get("heater_kw", 0.0),
            "cryocooler_kw_cmd": self.last.get("cryocooler_kw", 0.0), "lox_ullage_kpa": s["ull"]["lox"],
            "lh2_ullage_kpa": s["ull"]["lh2"], "lch4_ullage_kpa": s["ull"]["lch4"], "fuel_lox_t": s["fuel"]["lox"],
            "fuel_lh2_t": s["fuel"]["lh2"], "fuel_lch4_t": s["fuel"]["lch4"], "drill_rpm": 60.0,
            "drill_bit_temp_k": s["t_bus"] + 20, "auger_glaze_mm": s["glaze"], "auger_motor_amps": 12.0,
            "stack_fouling": 0.0, "stack_temp_k": s["t_bus"], "cell_voltage_v": 1.8, "solar_dust_coat": s["dust"],
            "gimbal_az_deg": 0.0, "edac_seu_count": s["seu"], "sel_latched": s["latched"], "health": s["health"],
            "tps_integrity": 1.0, "repair_parts_needed_t": (1.0 - s["health"]) * 2.0, "flare_active": e["flare"],
            "cme_eta_ticks": e["cme_eta"], "in_conjunction": e["conj"], "has_active_fault": s["latched"],
            "anomaly_code": "SEL" if s["latched"] else "", "fault_stress": 0.0, "recipe_streak": k,
            "orbital_debris_t": 0.0, "collision_risk_pct": e["risk"], "public_beacon": "", "storage_used_t": 10.0,
            "storage_cap_t": 100.0,
            "link_tier": e["link"],      # SIM-ONLY hint
        }
        err = None
        try:
            cmd = self.p.run(telem)
        except VmError as ex:
            err, cmd = str(ex), None
        if cmd is None:
            cmd = dict(self.last, duty_cycle=1.5)
            self.faults.append(f"tick {k}: vm_error {err}")
        raw_cmd = dict(cmd)
        if s["latched"]:
            if cmd.get("avionics_power_cycle"):
                s["latched"] = False
                cmd = {"duty_cycle": 0.0, "heater_kw": cmd.get("heater_kw", 0.0)}
            else:
                cmd = dict(self.last, duty_cycle=1.5, heater_kw=max(30.0, self.last.get("heater_kw", 0.0)))
                self.faults.append(f"tick {k}: sel_latched not cleared")
        if cmd.get("edac_scrub"):
            s["seu"] = 0
        if cmd.get("eds_dust_sweep_kw", 0) > 0:
            s["dust"] = max(0.0, s["dust"] - 0.05)
        if cmd.get("bakeout_kw", 0) > 0:
            s["glaze"] = max(0.0, s["glaze"] - 0.4)
        duty = float(cmd.get("duty_cycle", 1.0))
        heater = float(cmd.get("heater_kw", 0.0))
        cryo = float(cmd.get("cryocooler_kw", 0.0))
        extra = float(cmd.get("eds_dust_sweep_kw", 0.0)) + float(cmd.get("bakeout_kw", 0.0))
        dmg = 0.0
        for _ in range(8):
            dt_h = 8.64 / 8
            draw = RIG["base_draw_kw"] + duty * RIG["full_duty_draw_kw"] + heater + cryo + extra
            batt_kwh = s["batt"] * RIG["battery_cap_kwh"] + (gen_kw - draw) * dt_h
            ratio = 1.0
            if batt_kwh < 0:
                ratio = max(0.0, 1.0 + batt_kwh / max(1e-6, draw * dt_h))
                batt_kwh = 0.0
            s["batt"] = min(1.0, batt_kwh / RIG["battery_cap_kwh"])
            t = s["t_bus"]
            louver = min(1.0, max(0.045, (t - 268.0) / 18.0))
            q_rad = RIG["rad_cap_kw"] * louver * (t ** 4 - e["t_sink"] ** 4) / 9.190e9
            q_mli = (0.011 + 0.00075 * RIG["mli_proxy"]) * (t - e["t_env"])
            q_in = ratio * (RIG["heat_frac"] * (RIG["base_draw_kw"] + duty * RIG["full_duty_draw_kw"]) + heater
                            + 1.15 * cryo) + e["solar_heat_kw"]
            s["t_bus"] = min(700.0, max(20.0, t + (q_in - q_rad - q_mli) * dt_h / RIG["heat_cap_kwh_per_k"]))
            for p in ("lox", "lh2", "lch4"):
                cop = min(1.2, max(0.005, 0.28 * T_BOIL[p] / max(15.0, s["t_bus"] - T_BOIL[p])))
                s["ull"][p] = max(120.0, s["ull"][p] + (e["leak_kpa"] - ratio * cryo * cop * 0.9) / 8.0)
                if s["ull"][p] > 285.0:
                    s["fuel"][p] = max(0.0, s["fuel"][p] - 0.2)
                    s["ull"][p] = 270.0
                    dmg += 0.001
            if s["t_bus"] > 395.0:
                dmg += 0.28 / 8
            elif s["t_bus"] < 218.0:
                dmg += 0.03 / 8
            elif s["t_bus"] < 238.0:
                dmg += 0.004 / 8
        if e["risk"] > 1.2 and not cmd.get("evade_conjunction"):
            dmg += 0.05
        if s["seu"] > 6:
            dmg += 0.01
        s["health"] = max(0.0, s["health"] - dmg)
        self.min_h = min(self.min_h, s["health"])
        self.last = cmd
        self.k += 1
        return {"tick": k, "link": e["link"], "flare": e["flare"], "cme_eta": e["cme_eta"], "flux": e["flux"],
                "cmd": raw_cmd, "t_bus": round(s["t_bus"], 1), "batt": round(s["batt"], 3),
                "health": round(s["health"], 3), "shed": self.p.mem.get("shed"), "hold": self.p.mem.get("hold"),
                "flare_mode": self.p.mem.get("flare"), "ops": self.p.ops_call, "err": err}

    def result(self, scenario: str) -> dict:
        outcome = "survived" if self.min_h >= 0.80 else ("lost" if self.s["health"] <= 0.05 else "degraded")
        return {"scenario": scenario, "outcome": outcome, "ticks_run": self.k, "min_health": round(self.min_h, 4),
                "final_bus_temp_k": round(self.s["t_bus"], 1), "final_battery_pct": round(self.s["batt"], 3),
                "max_ops_tick": self.p.max_ops_call, "faults": self.faults[:10]}


def decode_log(mem: dict) -> list[dict]:
    lg, keys, li, ln = mem.get("log") or {}, mem.get("lk") or [], mem.get("li", 0), mem.get("ln", 0)
    cap = len(keys)
    out = []
    n = min(ln, cap)
    for j in range(n):
        ent = lg.get(keys[(li - n + j) % cap])
        if isinstance(ent, list) and len(ent) == 3:
            out.append({"tick": ent[0], "code": gen.LOG_CODES.get(ent[1], str(ent[1])), "value": ent[2]})
    return out


class StrictProgram(Program):
    """team-sample Program + the real-VM call semantics found on the paid stand (run 2, lunar_night):
    helper functions receive COPIES of their arguments, so a helper that mutates mem has no effect."""

    def __init__(self, source: str, entry: str = "step_site", kind: str = "site"):
        super().__init__(source, entry, kind)
        import ast as _ast
        import copy as _copy
        names = [n.name for n in _ast.parse(source).body if isinstance(n, _ast.FunctionDef) and n.name != entry]
        for name in names:
            fn = self.ns[name]
            self.ns[name] = (lambda f: (lambda *a: f(*_copy.deepcopy(a))))(fn)


def compile_program(over: dict | None = None) -> tuple[Program, str, dict]:
    src, p = gen.render(over)
    errs = gen.strict_lint(src)
    if errs:
        raise RuntimeError("strict lint failed: " + "; ".join(errs))
    return StrictProgram(src, "step_site", "site"), src, p


def run(scenario: str, over: dict | None = None, ticks: int = 72) -> dict:
    prog, src, p = compile_program(over)
    tw = Twin(prog, scenario, ticks)
    rows = []
    while not tw.done():
        rows.append(tw.step())
    res = tw.result(scenario)
    res["log"] = decode_log(prog.mem)
    res["mem_bytes"] = __import__("sim.vm_exec", fromlist=["mem_size"]).mem_size(prog.mem)
    res["src_bytes"] = len(src.encode())
    res["rows"] = rows
    return res


def selftest(verbose: bool = False) -> bool:
    ok = True
    checks = []
    for sc in STAND_SCENARIOS + EXTRA:
        over = {"plan_expires_tick": 10_000_000}
        r = run(sc, over)
        codes = [x["code"] for x in r["log"]]
        good = r["outcome"] == "survived" and not r["faults"] and r["max_ops_tick"] <= 2400 and r["mem_bytes"] <= 16384
        if sc == "cme_storm":
            good &= "FLARE_SAFE_ON" in codes and "SEL_POWER_CYCLE" in codes
        if sc == "lunar_night":
            good &= "SHED" in codes
        if sc == "comms_loss":
            good &= "COMMS_LOST" in codes and "HOLD_PLAN" in codes and "COMMS_BACK" in codes
        if sc == "flare_blackout":
            good &= all(c in codes for c in ("FLARE_SAFE_ON", "COMMS_LOST", "HOLD_PLAN", "COMMS_BACK", "SHED"))
        ok &= good
        checks.append((sc, good, r["outcome"], r["min_health"], r["max_ops_tick"], r["mem_bytes"], codes[:12]))
    # plan-expiry comms loss (no telem hint at all): the real-server path
    r = run("lunar_night", {"plan_expires_tick": 30, "comms_loss_ticks": 3})
    codes = [x["code"] for x in r["log"]]
    good = "COMMS_LOST" in codes and "HOLD_PLAN" in codes and r["outcome"] == "survived"
    ok &= good
    checks.append(("plan_expiry", good, r["outcome"], r["min_health"], r["max_ops_tick"], r["mem_bytes"], codes[:12]))
    for c in checks:
        print(("PASS" if c[1] else "FAIL"), c[0], "outcome", c[2], "min_health", c[3], "max_ops", c[4], "mem_B", c[5],
              "log", c[6])
    print("TWIN SELFTEST", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario")
    ap.add_argument("--trace", action="store_true")
    a = ap.parse_args()
    if a.scenario:
        r = run(a.scenario)
        rows = r.pop("rows")
        print(json.dumps(r, indent=1))
        if a.trace:
            for row in rows:
                print(row)
    else:
        sys.exit(0 if selftest() else 1)

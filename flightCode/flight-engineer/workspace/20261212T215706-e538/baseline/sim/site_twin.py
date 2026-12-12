#!/usr/bin/env python3
"""Simple step_site() thermal / power / cryo surrogate (local, $0) for site autonomy scripts.

    python3 -m sim.site_twin site_sw/site_fdir_v1.py               # all scenarios, 72 ticks
    python3 -m sim.site_twin site_sw/site_fdir_v1.py --scenario lunar_night --ticks 72 --trace

Doc-derived pieces (docs_physics s5): 8 thermal substeps per 8.64 h tick; radiator
Q_rad = P_rad_cap * louver(T) * (T^4 - T_sink^4) / 9.190e9 with louver = clamp((T - 268)/18, 0.045, 1);
MLI leak (0.011 + 0.00075 m_proxy)(T - T_env); cryocooler rejects 1.15x its draw into the bus; Carnot
COP = clamp(0.28 T_boil / max(15, T_hot - T_boil), 0.005, 1.2); relief vent above 285 kPa; bus limits
(freeze < 218 K, cold battery derate < 238 K, runaway > 395 K at -28% health/tick); latched actuators at
full draw when sel_latched is not handled or the script raises (docs_flight-vm s1).

ASSUMED (not in the docs; this is a surrogate, qualify on the $750 stand before trusting it): rig size,
heat capacity, scenario hazard timings, ullage pressure rates, damage rates other than runaway, and the
outcome rule (survived if min health >= 0.80, lost if final health <= 0.05).

coolant_leak (local only, not a stand scenario) replays our real compute-bus fault: Loop-A header at
179 kPa leaking 17.7 kPa/tick (server: "switch coolant_loop=2 to isolate onto Loop-B"). ASSUMED: each
loop carries half the radiator, scaled by pressure (>= 150 kPa = full); "stowed" keeps the old
louver-only behaviour. Passing also requires isolating Loop-A by the tick after it drops below 90 kPa
and <= 3 ticks above 335 K (v2 isolates but keeps full duty and overheats like v1).
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sim.vm_exec import VmError, load_program  # noqa: E402

SCENARIOS = ["lunar_night", "cme_storm", "cryo_boiloff", "silica_glaze", "high_heat", "kessler_debris",
             "orbital_conjunction"]
RIG = dict(solar_kw=60.0, battery_cap_kwh=2400.0, base_draw_kw=0.5, full_duty_draw_kw=40.0, heat_frac=0.85,
           rad_cap_kw=60.0, mli_proxy=5.0, heat_cap_kwh_per_k=10.0)   # ASSUMED rig
EXTRA_SCENARIOS = ["coolant_leak"]   # local-only: no $750 stand equivalent
LOOP_CODES = {0: "stowed", 1: "loop_a", 2: "loop_b", 3: "dual"}
T_BOIL = {"lox": 90.2, "lh2": 20.3, "lch4": 111.6}


def _scenario(name: str, ticks: int, rng: random.Random) -> list[dict]:
    env = []
    for k in range(ticks):
        e = dict(flux=1.0, t_sink=250.0, t_env=250.0, flare=False, cme_eta=-1.0, sel=False, seu=0,
                 risk=0.0, leak_kpa=2.0, dust=0.02, glaze=0.0, solar_heat_kw=6.0, leak_a=0.0)
        if name == "lunar_night":
            night = 8 <= k < 8 + 41            # ~14.8 days of darkness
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
        elif name == "coolant_leak":
            e["leak_a"] = 17.7 if k >= 4 else 0.0     # recorded leak rate, compute-bus-relaunch-1
        elif name in ("kessler_debris", "orbital_conjunction"):
            e["risk"] = 2.5 if k % 9 == 4 else 0.3
            e["sel"] = name == "kessler_debris" and k == 15
        e.setdefault("to_change", 99)
        env.append(e)
    return env


def run(program, scenario: str = "lunar_night", ticks: int = 72, seed: int = 42, trace: bool = False) -> dict:
    rng = random.Random(seed)
    env = _scenario(scenario, ticks, rng)
    s = dict(t_bus=285.0, batt=0.85, health=1.0, latched=False, ull={"lox": 160.0, "lh2": 170.0, "lch4": 150.0},
             fuel={"lox": 40.0, "lh2": 6.0, "lch4": 10.0}, glaze=0.0, dust=0.02, seu=0,
             pa=179.4 if scenario == "coolant_leak" else 210.0, pb=210.0)
    overheat, unisolated = 0, 0
    last = {"duty_cycle": 1.0, "heater_kw": 0.0, "cryocooler_kw": 0.0}
    min_h, rows, faults = 1.0, [], []
    for k, e in enumerate(env):
        if e["sel"]:
            s["latched"] = True
        s["seu"] += e["seu"]
        s["dust"] = max(s["dust"], e["dust"])
        s["glaze"] = max(s["glaze"], e["glaze"])
        gen = RIG["solar_kw"] * e["flux"] * (1.0 - s["dust"])
        telem = {
            "tick": k, "node_id": "shackleton_rim", "in_transit": False, "solar_flux": e["flux"],
            "ticks_to_lighting_change": e["to_change"], "env_temp_k": e["t_env"], "ambient_temp_k": e["t_env"],
            "bus_temp_k": s["t_bus"], "solar_gen_kw": gen, "nuclear_gen_kw": 0.0, "base_draw_kw": RIG["base_draw_kw"],
            "recipe_energy_mult": 1.0, "full_duty_draw_kw": RIG["full_duty_draw_kw"], "heat_gen_kw": 0.0,
            "heat_reject_kw": 0.0, "battery_kwh": s["batt"] * RIG["battery_cap_kwh"],
            "battery_cap_kwh": RIG["battery_cap_kwh"], "battery_pct": s["batt"], "last_power_ratio": 1.0,
            "last_thermal_ratio": 1.0, "loop_a_kpa": s["pa"], "loop_b_kpa": s["pb"],
            "coolant_loop_cmd": last.get("coolant_loop", "dual"),
            "heater_kw_cmd": last.get("heater_kw", 0.0), "cryocooler_kw_cmd": last.get("cryocooler_kw", 0.0),
            "lox_ullage_kpa": s["ull"]["lox"], "lh2_ullage_kpa": s["ull"]["lh2"], "lch4_ullage_kpa": s["ull"]["lch4"],
            "fuel_lox_t": s["fuel"]["lox"], "fuel_lh2_t": s["fuel"]["lh2"], "fuel_lch4_t": s["fuel"]["lch4"],
            "drill_rpm": 60.0, "drill_bit_temp_k": s["t_bus"] + 20, "auger_glaze_mm": s["glaze"],
            "auger_motor_amps": 12.0 + 4 * s["glaze"], "stack_fouling": 0.0, "stack_temp_k": s["t_bus"],
            "cell_voltage_v": 1.8, "solar_dust_coat": s["dust"], "gimbal_az_deg": 0.0, "edac_seu_count": s["seu"],
            "sel_latched": s["latched"], "health": s["health"], "tps_integrity": 1.0,
            "repair_parts_needed_t": (1.0 - s["health"]) * 2.0, "flare_active": e["flare"],
            "cme_eta_ticks": e["cme_eta"], "in_conjunction": False, "has_active_fault": s["latched"],
            "anomaly_code": "SEL" if s["latched"] else "", "fault_stress": 0.0, "recipe_streak": k,
            "orbital_debris_t": 0.0, "collision_risk_pct": e["risk"], "public_beacon": "", "storage_used_t": 10.0,
            "storage_cap_t": 100.0,
        }
        err = None
        try:
            cmd = program.run(telem)
        except VmError as ex:
            err = str(ex)
            cmd = None
        if cmd is None:
            cmd = dict(last, duty_cycle=1.5)    # latched at full draw
            faults.append(f"tick {k}: vm_error {err}")
        if s["latched"]:
            if cmd.get("avionics_power_cycle"):
                s["latched"] = False
                cmd = {"duty_cycle": 0.0, "heater_kw": cmd.get("heater_kw", 0.0)}
            else:
                cmd = dict(last, duty_cycle=1.5, heater_kw=max(30.0, last.get("heater_kw", 0.0)))
                faults.append(f"tick {k}: sel_latched not cleared")
        if cmd.get("edac_scrub"):
            s["seu"] = 0
        if cmd.get("eds_dust_sweep_kw", 0) > 0:
            s["dust"] = max(0.0, s["dust"] - 0.05)
        if cmd.get("bakeout_kw", 0) > 0:
            s["glaze"] = max(0.0, s["glaze"] - 0.4)
        loop = cmd.get("coolant_loop", "dual")
        loop = LOOP_CODES.get(loop, loop)
        use_a = loop in ("loop_a", "dual", "stowed")
        use_b = loop in ("loop_b", "dual", "stowed")
        rad_frac = 0.5 * use_a * min(1.0, s["pa"] / 150.0) + 0.5 * use_b * min(1.0, s["pb"] / 150.0)
        if use_a and s["pa"] < 90.0:
            unisolated += 1
            if unisolated > 1:
                faults.append(f"tick {k}: leaking Loop-A ({s['pa']:.0f} kPa) still in circuit")
        duty = float(cmd.get("duty_cycle", 1.0))
        heater = float(cmd.get("heater_kw", 0.0))
        cryo = float(cmd.get("cryocooler_kw", 0.0))
        extra = float(cmd.get("eds_dust_sweep_kw", 0.0)) + float(cmd.get("bakeout_kw", 0.0))
        dmg = 0.0
        for _ in range(8):                      # 8 substeps per tick (docs_physics s5)
            dt_h = 8.64 / 8
            draw = RIG["base_draw_kw"] + duty * RIG["full_duty_draw_kw"] + heater + cryo + extra
            net_kwh = (gen - draw) * dt_h
            batt_kwh = s["batt"] * RIG["battery_cap_kwh"] + net_kwh
            ratio = 1.0
            if batt_kwh < 0:
                ratio = max(0.0, 1.0 + batt_kwh / max(1e-6, draw * dt_h))
                batt_kwh = 0.0
            s["batt"] = min(1.0, batt_kwh / RIG["battery_cap_kwh"])
            t = s["t_bus"]
            louver = min(1.0, max(0.045, (t - 268.0) / 18.0))
            q_rad = RIG["rad_cap_kw"] * rad_frac * louver * (t ** 4 - e["t_sink"] ** 4) / 9.190e9
            q_mli = (0.011 + 0.00075 * RIG["mli_proxy"]) * (t - e["t_env"])
            q_in = ratio * (RIG["heat_frac"] * (RIG["base_draw_kw"] + duty * RIG["full_duty_draw_kw"]) + heater
                            + 1.15 * cryo) + e["solar_heat_kw"]
            s["t_bus"] = min(700.0, max(20.0, t + (q_in - q_rad - q_mli) * dt_h / RIG["heat_cap_kwh_per_k"]))
            for p in ("lox", "lh2", "lch4"):
                cop = min(1.2, max(0.005, 0.28 * T_BOIL[p] / max(15.0, s["t_bus"] - T_BOIL[p])))
                s["ull"][p] += (e["leak_kpa"] - ratio * cryo * cop * 0.9) / 8.0
                s["ull"][p] = max(120.0, s["ull"][p])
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
        s["pa"] = max(0.0, s["pa"] - e["leak_a"])
        overheat += s["t_bus"] > 335.0             # compute derate threshold
        min_h = min(min_h, s["health"])
        last = cmd
        if trace:
            rows.append(dict(tick=k, t_bus=round(s["t_bus"], 1), batt=round(s["batt"], 3), duty=duty, heater=heater,
                             cryo=cryo, health=round(s["health"], 3), ull_max=round(max(s["ull"].values()), 1)))
    # coolant_leak also fails on sustained overheat: that derate is what cost the real buses their revenue
    leak_ok = scenario != "coolant_leak" or (unisolated <= 1 and overheat <= 3)
    outcome = "survived" if min_h >= 0.80 and leak_ok else (
        "lost" if s["health"] <= 0.05 else "degraded")
    return {"scenario": scenario, "outcome": outcome, "ticks_run": ticks, "min_health": round(min_h, 4),
            "final_bus_temp_k": round(s["t_bus"], 1), "overheat_ticks": overheat, "final_battery_pct": round(s["batt"], 3),
            "max_ops_tick": program.max_ops_call, "faults": faults[:10], "trace": rows}


# Contract checks from the real bus losses (v3 on buses 5/3, ticks 1540/1584). They test commands, not the
# surrogate's thermal calibration: the real bus jumped 278 -> 391 K in ONE tick at full duty on one loop.
ONE_LOOP_MAX_DUTY = 0.55   # v4's single-loop cap


def check_contract(load, max_duty: float = ONE_LOOP_MAX_DUTY) -> list[str]:
    """load() -> a fresh program (empty mem, as after bind_site_autonomy). Returns violations; [] = pass."""
    one_loop = {"bus_temp_k": 272.0, "battery_pct": 0.9, "solar_flux": 1.0, "loop_a_kpa": 0.0, "loop_b_kpa": 210.0,
                "health": 0.87, "battery_cap_kwh": 130.0, "full_duty_draw_kw": 40.0}
    bad = []
    try:
        d = load().run(dict(one_loop)).get("duty_cycle", 1.0)
        if d > ONE_LOOP_MAX_DUTY:
            bad.append(f"attach: freshly bound program commands duty {d} on a cold one-loop bus")
        prog, peak = load(), 0.0
        for k in range(60):
            peak = max(peak, prog.run(dict(one_loop, tick=k, bus_temp_k=290.0)).get("duty_cycle", 1.0))
        if peak > max_duty:
            bad.append(f"creep: duty climbs to {peak} after 60 calm ticks on one loop")
    except VmError as ex:
        bad.append(f"vm_error on valid telemetry: {ex}")
    for key in ("bus_temp_k", "loop_a_kpa", "loop_b_kpa", "battery_pct", "health"):
        try:
            load().run(dict(one_loop, **{key: None}))
        except VmError as ex:
            bad.append(f"null {key}: {str(ex)[:80]} (VmError latches full draw)")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script")
    ap.add_argument("--scenario", choices=SCENARIOS + EXTRA_SCENARIOS)
    ap.add_argument("--ticks", type=int, default=72)
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--max-duty", type=float, default=ONE_LOOP_MAX_DUTY,
                    help="one-loop duty limit for the creep check (0.55 compute; 1.0 power-beaming buses)")
    a = ap.parse_args(argv)
    ok = True
    for sc in ([a.scenario] if a.scenario else SCENARIOS + EXTRA_SCENARIOS):
        res = run(load_program(a.script), sc, a.ticks, trace=a.trace)
        ok &= res["outcome"] == "survived"
        tr = res.pop("trace")
        print(json.dumps(res))
        for row in tr:
            print("   ", row)
    contract = check_contract(lambda: load_program(a.script), a.max_duty)
    print(json.dumps({"contract": contract or "ok"}))
    ok &= not contract
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

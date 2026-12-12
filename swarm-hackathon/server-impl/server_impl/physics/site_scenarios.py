"""Edge-site step_site() simulation and the 7 HITL autonomy scenarios.

`run_site_tick(program, site_state, env, mem)` advances ONE off-Earth site by
one tick: it builds the raw step_site telem (every key of docs_flight-vm §3,
including inv_<commodity> for all 18 commodities and dep_<commodity> for the 5
deposit types), runs the VM (2,400 ops, 16,384 B mem), applies the actuator
outputs and integrates power, thermal (8 substeps), cryo and hazards. It is
used by both the autonomy stand and the live tick engine.

Latching (docs): if step_site raises a VmError or sel_latched is True, the
previous actuator commands stay latched at full power draw until cleared
(`avionics_power_cycle: True` clears a latch-up).

`run_autonomy(program, scenario, ticks=72, seed=42)` runs one scenario and
returns {scenario, outcome (survived|degraded|lost|vm_error), ticks_run,
min_health, final_health, min_bus_temp_k, max_bus_temp_k, min_battery_pct,
propellant_vented_t, vm_errors, events, trace}.

Everything quantitative below that is not quoted from /docs/physics is
INVENTED for this mock (site sizing, hazard rates, damage per tick, outcome
thresholds) and listed in the README:
* survived: min_health >= 0.80; lost: final_health <= 0.05; else degraded.
* freeze (< 218 K): -5 %/tick; runaway (> 395 K): -28 %/tick (doc);
  brownout (battery empty, power_ratio < 0.5): -1 %/tick; SEL latch: -2 %/tick;
  CME impact: -4 % * duty; relief-valve cycling: -0.5 %/tick; auger glaze > 1.5 mm:
  -3 %/tick; unevaded debris hit: -30 %.
"""

from __future__ import annotations

import math
import random
from copy import deepcopy

from server_impl.vm import SITE_MEM_BYTES, SITE_OPS_PER_TICK, VmError

from .thermal import (
    COOLANT_LOOP_FACTOR, SUBSTEP_HOURS, SUBSTEPS, battery_derate, bus_substep, cryo_substep, normalize_coolant,
    thermal_throttle,
)

COMMODITIES = [
    "regolith", "water_ice", "lox", "lh2", "rp1", "lch4", "xenon", "metals", "silicon", "rare_earths", "refined_rare",
    "structural_parts", "avionics", "thorium_isotopes", "pgms", "zero_g_semiconductors", "zblan_fiber", "zero_g_biopharma",
]
DEPOSITS = ["regolith", "water_ice", "rare_earths", "thorium_isotopes", "pgms"]
SCENARIOS = ("lunar_night", "cme_storm", "cryo_boiloff", "silica_glaze", "high_heat", "kessler_debris", "orbital_conjunction")

DEFAULT_CMD = {
    "duty_cycle": 1.0, "enabled": True, "priority": 3, "recipe": None, "extract_target": None,
    "power_beam_target_node": None, "auto_repair": False, "repair_kw": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0,
    "coolant_loop": "dual", "drill_rpm": 0.0, "bakeout_kw": 0.0, "purge_valve_open": False, "eds_dust_sweep_kw": 0.0,
    "gimbal_dither": False, "edac_scrub": False, "avionics_power_cycle": False, "evade_conjunction": False, "vent": None,
}
_RANGES = {
    "duty_cycle": (0.0, 1.5), "priority": (1, 5), "repair_kw": (0.0, 1e6), "heater_kw": (0.0, 150.0),
    "cryocooler_kw": (0.0, 120.0), "drill_rpm": (-120.0, 180.0), "bakeout_kw": (0.0, 50.0), "eds_dust_sweep_kw": (0.0, 25.0),
}
_BOOLS = ("enabled", "auto_repair", "purge_valve_open", "gimbal_dither", "edac_scrub", "avionics_power_cycle", "evade_conjunction")
_STRS = ("recipe", "extract_target", "power_beam_target_node")


def new_site_state(**overrides) -> dict:
    """Default lunar-surface industrial rig (INVENTED sizing)."""
    s = {
        "node_id": "moon_site", "in_transit": False,
        "solar_peak_kw": 60.0, "nuclear_gen_kw": 12.0, "base_draw_kw": 6.0, "full_duty_draw_kw": 40.0,
        "recipe_energy_mult": 1.0, "solar_absorb_kw": 20.0, "radiator_cap_kw": 80.0, "m_proxy": 20.0,
        "battery_kwh": 480.0, "battery_cap_kwh": 600.0, "bus_temp_k": 285.0, "health": 1.0, "tps_integrity": 1.0,
        "loop_a_kpa": 180.0, "loop_b_kpa": 180.0,
        "fuel": {"lox": 0.0, "lh2": 0.0, "lch4": 0.0}, "ullage": {"lox": 120.0, "lh2": 120.0, "lch4": 120.0},
        "drill_bit_temp_k": 260.0, "auger_glaze_mm": 0.0, "auger_motor_amps": 0.0,
        "stack_fouling": 0.0, "stack_temp_k": 300.0, "cell_voltage_v": 1.8,
        "solar_dust_coat": 0.0, "gimbal_az_deg": 0.0, "edac_seu_count": 0, "sel_latched": False,
        "orbital_debris_t": 0.0, "public_beacon": False, "storage_cap_t": 400.0,
        "inventory": {c: 0.0 for c in COMMODITIES}, "deposits": {d: 0.0 for d in DEPOSITS},
        "cmd": dict(DEFAULT_CMD), "last_power_ratio": 1.0, "last_thermal_ratio": 1.0, "heat_gen_kw": 0.0,
        "heat_reject_kw": 0.0, "solar_gen_kw": 0.0, "recipe_streak": 0, "has_active_fault": False,
        "anomaly_code": "", "fault_stress": 0.0, "propellant_vented_t": 0.0,
    }
    s["inventory"]["structural_parts"] = 2.0
    s.update(overrides)
    return s


def _validate_cmd(out) -> dict:
    """Validate + clamp a step_site return dict. Raises VmError on wrong types."""
    if not isinstance(out, dict):
        raise VmError(f"step_site() must return a dict, got {type(out).__name__}")
    cmd = {}
    for k, v in out.items():
        if k in _RANGES:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and math.isnan(v)):
                raise VmError(f"actuator {k!r} must be a number")
            lo, hi = _RANGES[k]
            cmd[k] = min(hi, max(lo, v))
        elif k in _BOOLS:
            cmd[k] = bool(v)
        elif k in _STRS:
            cmd[k] = None if v is None else str(v)
        elif k == "coolant_loop":
            cmd[k] = normalize_coolant(v)
        elif k == "vent":
            if v is not None and not isinstance(v, dict):
                raise VmError("vent must be a dict {commodity: tonnes}")
            cmd[k] = {str(c): max(0.0, float(t)) for c, t in (v or {}).items() if isinstance(t, (int, float))}
        # unknown keys are ignored
    return cmd


def build_site_telem(s: dict, env: dict) -> dict:
    cmd = s["cmd"]
    t = {
        "tick": env.get("tick", 0), "node_id": s["node_id"], "in_transit": s["in_transit"],
        "solar_flux": env.get("solar_flux", 1.0), "ticks_to_lighting_change": env.get("ticks_to_lighting_change", -1),
        "env_temp_k": env.get("env_temp_k", 250.0), "ambient_temp_k": env.get("env_temp_k", 250.0),
        "bus_temp_k": s["bus_temp_k"], "solar_gen_kw": s["solar_gen_kw"], "nuclear_gen_kw": s["nuclear_gen_kw"],
        "base_draw_kw": s["base_draw_kw"], "recipe_energy_mult": s["recipe_energy_mult"],
        "full_duty_draw_kw": s["full_duty_draw_kw"], "heat_gen_kw": s["heat_gen_kw"], "heat_reject_kw": s["heat_reject_kw"],
        "battery_kwh": s["battery_kwh"], "battery_cap_kwh": s["battery_cap_kwh"],
        "battery_pct": s["battery_kwh"] / s["battery_cap_kwh"] if s["battery_cap_kwh"] > 0 else 0.0,
        "last_power_ratio": s["last_power_ratio"], "last_thermal_ratio": s["last_thermal_ratio"],
        "loop_a_kpa": s["loop_a_kpa"], "loop_b_kpa": s["loop_b_kpa"], "coolant_loop_cmd": cmd["coolant_loop"],
        "heater_kw_cmd": cmd["heater_kw"], "cryocooler_kw_cmd": cmd["cryocooler_kw"],
        "lox_ullage_kpa": s["ullage"]["lox"], "lh2_ullage_kpa": s["ullage"]["lh2"], "lch4_ullage_kpa": s["ullage"]["lch4"],
        "fuel_lox_t": s["fuel"]["lox"], "fuel_lh2_t": s["fuel"]["lh2"], "fuel_lch4_t": s["fuel"]["lch4"],
        "drill_rpm": cmd["drill_rpm"], "drill_bit_temp_k": s["drill_bit_temp_k"], "auger_glaze_mm": s["auger_glaze_mm"],
        "auger_motor_amps": s["auger_motor_amps"], "stack_fouling": s["stack_fouling"], "stack_temp_k": s["stack_temp_k"],
        "cell_voltage_v": s["cell_voltage_v"], "solar_dust_coat": s["solar_dust_coat"], "gimbal_az_deg": s["gimbal_az_deg"],
        "edac_seu_count": s["edac_seu_count"], "sel_latched": s["sel_latched"], "health": s["health"],
        "tps_integrity": s["tps_integrity"], "repair_parts_needed_t": round(max(0.0, 1.0 - s["health"]) * 2.0, 4),
        "flare_active": env.get("flare_active", False), "cme_eta_ticks": float(env.get("cme_eta_ticks", -1.0)),
        "in_conjunction": env.get("in_conjunction", False), "has_active_fault": s["has_active_fault"],
        "anomaly_code": s["anomaly_code"], "fault_stress": s["fault_stress"], "recipe_streak": s["recipe_streak"],
        "orbital_debris_t": env.get("orbital_debris_t", s["orbital_debris_t"]),
        "collision_risk_pct": env.get("collision_risk_pct", 0.0), "public_beacon": s["public_beacon"],
        "storage_used_t": round(sum(s["inventory"].values()), 4), "storage_cap_t": s["storage_cap_t"],
    }
    for c in COMMODITIES:
        t[f"inv_{c}"] = s["inventory"].get(c, 0.0)
    for d in DEPOSITS:
        t[f"dep_{d}"] = s["deposits"].get(d, 0.0)
    return t


def run_site_tick(program, s: dict, env: dict, mem: dict, rng: random.Random | None = None) -> dict:
    """Advance one site by one tick. Mutates `s` and `mem`. Returns a tick report."""
    rng = rng or random.Random(int(env.get("tick", 0)))
    events: list[str] = []
    tick = env.get("tick", 0)
    telem = build_site_telem(s, env)
    vm_error = None
    new_cmd = None
    if program is not None:
        try:
            out = program.run(telem, mem, SITE_OPS_PER_TICK, SITE_MEM_BYTES)
            new_cmd = _validate_cmd(out)
        except VmError as exc:
            vm_error = f"{exc.message}" + (f" (line {exc.line})" if exc.line else "")
            events.append(f"tick {tick}: step_site VmError: {vm_error}; actuators latched")
    power_cycle = bool(new_cmd and new_cmd.get("avionics_power_cycle"))
    latched = s["sel_latched"] or vm_error is not None
    if s["sel_latched"] and power_cycle:
        s["sel_latched"] = False
        s["edac_seu_count"] = 0
        latched = False
        events.append(f"tick {tick}: avionics power cycle cleared SEL latch-up")
    if not latched and new_cmd is not None:
        merged = dict(s["cmd"])
        merged.update({k: v for k, v in new_cmd.items() if k != "avionics_power_cycle"})
        s["cmd"] = merged
    cmd = s["cmd"]

    # ---- effective actuator settings --------------------------------------
    duty = cmd["duty_cycle"] if cmd.get("enabled", True) else 0.0
    if power_cycle:
        duty = 0.0  # rebooting this tick
    if latched:
        duty = max(1.0, duty)  # latched at full power draw
    heater = cmd["heater_kw"]
    cryo = cmd["cryocooler_kw"]
    bakeout = cmd["bakeout_kw"]
    eds = cmd["eds_dust_sweep_kw"]
    repair_kw = cmd["repair_kw"] if cmd.get("auto_repair") else 0.0
    drill = cmd["drill_rpm"]
    evade = bool(cmd.get("evade_conjunction")) and not latched
    loop_factor = COOLANT_LOOP_FACTOR[normalize_coolant(cmd["coolant_loop"])]
    t_env = env.get("env_temp_k", 250.0)
    t_sink = env.get("sink_temp_k", t_env)
    flux = env.get("solar_flux", 1.0)

    # ---- power / thermal substeps ---------------------------------------------
    min_ratio = 1.0
    heat_gen = rejected = solar = 0.0
    for _ in range(SUBSTEPS):
        tt = thermal_throttle(s["bus_temp_k"])
        eff_duty = duty * tt
        solar = s["solar_peak_kw"] * flux * (1.0 - s["solar_dust_coat"])
        gen = solar + s["nuclear_gen_kw"]
        demand = (s["base_draw_kw"] + eff_duty * s["full_duty_draw_kw"] * s["recipe_energy_mult"] + heater + cryo
                  + bakeout + eds + repair_kw + abs(drill) / 180.0 * 8.0 + (15.0 if evade else 0.0))
        cap = s["battery_cap_kwh"] * battery_derate(s["bus_temp_k"])
        net = gen - demand
        b = s["battery_kwh"] + net * SUBSTEP_HOURS
        ratio = 1.0
        if b < 0.0:
            available = gen + s["battery_kwh"] / SUBSTEP_HOURS
            ratio = max(0.0, available / demand) if demand > 0 else 1.0
            b = 0.0
        s["battery_kwh"] = min(cap, b)
        min_ratio = min(min_ratio, ratio)
        consumed = demand * ratio
        cryo_heat = 1.15 * cryo * ratio
        heat_gen = consumed - cryo * ratio + cryo_heat + s["solar_absorb_kw"] * flux
        t_new, rejected = bus_substep(s["bus_temp_k"], heat_gen, s["radiator_cap_kw"], t_sink, s["m_proxy"], t_env, loop_factor)
        s["bus_temp_k"] = t_new
        if any(v > 1e-6 for v in s["fuel"].values()):
            res = cryo_substep(s["fuel"], s["ullage"], max(s["bus_temp_k"], t_env), cryo * ratio)
            vented = sum(res["vented_t"].values())
            if vented > 0:
                s["propellant_vented_t"] += vented
                s["_venting"] = True
    s["solar_gen_kw"] = solar
    s["heat_gen_kw"] = heat_gen
    s["heat_reject_kw"] = rejected
    s["last_power_ratio"] = min_ratio
    s["last_thermal_ratio"] = thermal_throttle(s["bus_temp_k"])

    # ---- hazards ------------------------------------------------------------------
    dmg = 0.0
    T = s["bus_temp_k"]
    if T > 395.0:
        dmg += 0.28
        events.append(f"tick {tick}: thermal runaway, bus {T:.1f} K > 395 K")
    if T < 218.0:
        dmg += 0.05
        events.append(f"tick {tick}: bus freeze damage, {T:.1f} K < 218 K")
    if min_ratio < 0.5 and s["battery_kwh"] <= 1e-6:
        dmg += 0.01
        events.append(f"tick {tick}: brownout (power ratio {min_ratio:.2f})")
    if s.pop("_venting", False):
        dmg += 0.005
        events.append(f"tick {tick}: cryo relief valves venting ({s['propellant_vented_t']:.2f} t total)")
    if cmd.get("purge_valve_open"):
        for k in s["ullage"]:
            if s["fuel"][k] > 0:
                s["fuel"][k] *= 0.99
            s["ullage"][k] = min(s["ullage"][k], 150.0)
    for c, tonnes in (cmd.get("vent") or {}).items():
        if c in s["fuel"]:
            take = min(tonnes, s["fuel"][c])
            s["fuel"][c] -= take
        elif c in s["inventory"]:
            s["inventory"][c] = max(0.0, s["inventory"][c] - tonnes)
    if env.get("flare_active"):
        s["edac_seu_count"] += rng.randint(0, 3)
    if cmd.get("edac_scrub") and not latched:
        s["edac_seu_count"] = 0
    if not s["sel_latched"] and s["edac_seu_count"] > 4 and rng.random() < 0.25:
        s["sel_latched"] = True
        events.append(f"tick {tick}: single-event latch-up (SEU count {s['edac_seu_count']})")
    if env.get("cme_impact"):
        dmg += 0.04 * min(1.5, duty)
        if rng.random() < (0.9 if duty > 0.3 else 0.4):
            s["sel_latched"] = True
            events.append(f"tick {tick}: CME impact -> SEL latch-up")
        else:
            events.append(f"tick {tick}: CME impact absorbed")
    if s["sel_latched"]:
        dmg += 0.02
    # dust
    s["solar_dust_coat"] = min(0.9, s["solar_dust_coat"] + env.get("dust_rate", 0.0))
    if eds > 0:
        s["solar_dust_coat"] = max(0.0, s["solar_dust_coat"] - 0.03 * eds / 12.0)
    # drilling + glaze
    s["drill_bit_temp_k"] = max(t_env, s["drill_bit_temp_k"] + (abs(drill) / 180.0) * 12.0 - 0.15 * (s["drill_bit_temp_k"] - t_env))
    if drill > 120.0:
        s["auger_glaze_mm"] += env.get("glaze_rate", 0.02) * (drill / 120.0)
    if drill < 0:
        s["auger_glaze_mm"] = max(0.0, s["auger_glaze_mm"] - 0.08 * (-drill / 40.0))
    if bakeout > 0:
        s["auger_glaze_mm"] = max(0.0, s["auger_glaze_mm"] - 0.02 * bakeout / 10.0)
    s["auger_motor_amps"] = abs(drill) * 0.2 * (1.0 + 2.0 * s["auger_glaze_mm"])
    if s["auger_glaze_mm"] > 1.5 and drill != 0:
        dmg += 0.03
        s["has_active_fault"] = True
        s["anomaly_code"] = "auger_glaze_overcurrent"
        events.append(f"tick {tick}: auger glaze {s['auger_glaze_mm']:.2f} mm, motor overcurrent")
    elif s["anomaly_code"] == "auger_glaze_overcurrent":
        s["has_active_fault"] = False
        s["anomaly_code"] = ""
    # debris
    risk = env.get("collision_risk_pct", 0.0)
    if risk > 1.2 and not evade:
        if rng.random() < min(0.9, risk / 100.0 * 8.0):
            dmg += 0.30
            events.append(f"tick {tick}: debris strike (collision risk {risk:.1f} %)")
    # repair
    if cmd.get("auto_repair") and s["health"] < 1.0 and s["inventory"].get("structural_parts", 0.0) >= 0.05:
        s["inventory"]["structural_parts"] -= 0.05
        s["health"] = min(1.0, s["health"] + 0.02)
    s["fault_stress"] = round(dmg, 4)
    s["health"] = max(0.0, s["health"] - dmg)
    return {
        "tick": tick, "cmd": dict(cmd), "latched": latched, "vm_error": vm_error, "effective_duty": duty * s["last_thermal_ratio"],
        "power_ratio": min_ratio, "damage": dmg, "health": s["health"], "bus_temp_k": s["bus_temp_k"],
        "battery_pct": s["battery_kwh"] / s["battery_cap_kwh"] if s["battery_cap_kwh"] else 0.0, "events": events,
    }


# ------------------------------------------------------------------ scenarios

def _lighting(period_day: int, period_night: int, start_night: int, tick: int) -> tuple[bool, int]:
    cyc = period_day + period_night
    p = (tick - start_night) % cyc
    if p < period_night:
        return False, period_night - p
    return True, cyc - p


def scenario_setup(name: str) -> tuple[dict, callable]:
    """Return (initial site_state, env(tick, rng) -> dict) for a scenario (all INVENTED)."""
    if name == "lunar_night":
        s = new_site_state(node_id="moon_equatorial_site", solar_dust_coat=0.03)

        def env(t, rng):
            day, eta = _lighting(41, 41, 4, t)
            return {"tick": t, "solar_flux": 1.0 if day else 0.0, "ticks_to_lighting_change": eta,
                    "env_temp_k": 380.0 if day else 100.0, "sink_temp_k": 250.0 if day else 95.0}
        return s, env
    if name == "cme_storm":
        s = new_site_state(node_id="shackleton_rim")

        def env(t, rng):
            cmes = (12, 40)
            eta = min([c - t for c in cmes if c >= t], default=-1)
            return {"tick": t, "solar_flux": 0.95, "env_temp_k": 250.0, "sink_temp_k": 200.0,
                    "flare_active": any(c - 6 <= t <= c + 2 for c in cmes), "cme_eta_ticks": float(eta) if 0 <= eta <= 6 else -1.0,
                    "cme_impact": t in cmes}
        return s, env
    if name == "cryo_boiloff":
        s = new_site_state(node_id="llo_depot", fuel={"lox": 60.0, "lh2": 12.0, "lch4": 15.0},
                           ullage={"lox": 180.0, "lh2": 200.0, "lch4": 170.0}, solar_peak_kw=160.0)

        def env(t, rng):
            return {"tick": t, "solar_flux": 0.6, "env_temp_k": 330.0, "sink_temp_k": 240.0}
        return s, env
    if name == "silica_glaze":
        s = new_site_state(node_id="mars_jezero", solar_peak_kw=120.0, deposits={"regolith": 0.9, "water_ice": 0.05, "rare_earths": 0.004,
                                                            "thorium_isotopes": 0.0, "pgms": 0.0})
        s["cmd"]["drill_rpm"] = 150.0

        def env(t, rng):
            return {"tick": t, "solar_flux": 0.45, "env_temp_k": 215.0, "sink_temp_k": 190.0, "glaze_rate": 0.10,
                    "dust_rate": 0.01}
        return s, env
    if name == "high_heat":
        s = new_site_state(node_id="mercury_terminator", solar_absorb_kw=45.0)

        def env(t, rng):
            spike = 20 <= t < 40
            return {"tick": t, "solar_flux": 1.6 if spike else 1.3, "env_temp_k": 420.0, "sink_temp_k": 330.0}
        return s, env
    if name == "kessler_debris":
        s = new_site_state(node_id="leo_return", solar_absorb_kw=15.0)

        def env(t, rng):
            day = (t % 3) != 0
            risk = 2.5 + rng.random() * 3.0 if t % 5 == 3 else rng.random() * 0.6
            return {"tick": t, "solar_flux": 0.66, "env_temp_k": 255.0, "sink_temp_k": 245.0 if day else 195.0,
                    "orbital_debris_t": 3.0 + 0.05 * t, "collision_risk_pct": risk}
        return s, env
    if name == "orbital_conjunction":
        s = new_site_state(node_id="geo_ring", solar_absorb_kw=15.0)

        def env(t, rng):
            conj = 30 <= t <= 36
            risk = 1.8 + rng.random() * 2.0 if t in (10, 22, 47, 61) else 0.1
            return {"tick": t, "solar_flux": 0.98, "env_temp_k": 250.0, "sink_temp_k": 190.0, "in_conjunction": conj,
                    "collision_risk_pct": risk, "orbital_debris_t": 0.4}
        return s, env
    raise ValueError(f"unknown scenario {name!r}")


def run_autonomy(program, scenario: str = "lunar_night", ticks: int = 72, seed: int = 42) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}")
    ticks = max(1, min(72, int(ticks)))
    prog = program.fork() if program is not None else None
    rng = random.Random(int(seed))
    s, env_fn = scenario_setup(scenario)
    s = deepcopy(s)
    mem: dict = {}
    events: list[str] = []
    trace = []
    min_h = s["health"]
    min_T = max_T = s["bus_temp_k"]
    min_b = 1.0
    vm_errors = 0
    first_err = None
    ran = 0
    for t in range(ticks):
        env = env_fn(t, rng)
        rep = run_site_tick(prog, s, env, mem, rng)
        ran += 1
        events.extend(rep["events"])
        if rep["vm_error"]:
            vm_errors += 1
            first_err = first_err or rep["vm_error"]
        min_h = min(min_h, s["health"])
        min_T, max_T = min(min_T, s["bus_temp_k"]), max(max_T, s["bus_temp_k"])
        min_b = min(min_b, rep["battery_pct"])
        trace.append({"tick": t, "health": round(s["health"], 4), "bus_temp_k": round(s["bus_temp_k"], 2),
                      "battery_pct": round(rep["battery_pct"], 4), "power_ratio": round(rep["power_ratio"], 3),
                      "duty": round(rep["effective_duty"], 3), "sel_latched": s["sel_latched"],
                      "solar_flux": env.get("solar_flux", 0.0)})
        if s["health"] <= 0.05:
            events.append(f"tick {t}: site lost (health {s['health']:.2f})")
            break
    if vm_errors:
        outcome = "vm_error"
    elif s["health"] <= 0.05:
        outcome = "lost"
    elif min_h >= 0.80:
        outcome = "survived"
    else:
        outcome = "degraded"
    return {
        "scenario": scenario, "outcome": outcome, "ticks_run": ran, "seed": seed,
        "min_health": round(min_h, 4), "final_health": round(s["health"], 4),
        "min_bus_temp_k": round(min_T, 2), "max_bus_temp_k": round(max_T, 2), "min_battery_pct": round(min_b, 4),
        "propellant_vented_t": round(s["propellant_vented_t"], 3), "vm_errors": vm_errors, "first_vm_error": first_err,
        "ops_used_last_tick": prog.ops_used_last if prog else 0, "events": events[:200], "trace": trace,
    }

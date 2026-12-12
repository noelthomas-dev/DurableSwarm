# site_fdir_v3 (v2 + peak-temperature duty limiter): off-Earth site autonomy (step_site), once per tick at zero light-time lag.
#
# Contract: docs_flight-vm.txt s3. Budget: 2,400 ops/tick, 16,384 B mem. A VmError or an unhandled
# sel_latched leaves the last actuator commands latched at FULL power draw, so this script never raises:
# every telem read goes through d.get() with a safe default.
#
# Reflexes in strict priority order (cb_site-autonomy-fdir "Survival Priority Order"):
#  1. Radiation latch-up: sel_latched -> avionics_power_cycle + duty 0, return immediately (nothing else
#     matters until the bus is back). EDAC SEUs -> edac_scrub.
#  2. Debris conjunction: collision_risk_pct > 1.2 -> evade_conjunction.
#  3. Power: shed load for flares / CME arrival (cme_eta_ticks <= 2) / low battery. Lunar night duty cycling:
#     when solar_flux is ~0, budget the battery over ticks_to_lighting_change so we reach dawn with >= 30%.
#  4. Thermal: hold bus_temp_k in 245..335 K (freeze < 218 K, cold battery derate < 238 K,
#     compute derate > 335 K, runaway > 395 K). Heater below 250 K; above 320 K trim duty to 0.7, above 330 K shed duty
#     linearly to 0 at 355 K and run dual coolant loops.
#  5. Cryo boil-off: cryocooler when any ullage > 225 kPa (relief vents at 285 kPa). Size it from the
#     worst ullage; the cooler dumps 1.15x its power as heat into our own bus, so cap it at 25 kW once the bus passes 310 K.
#  6. Housekeeping when power allows: dust sweep, auger bakeout, auto-repair.
import math

T_HEAT_ON = 250.0
T_HEAT_TARGET = 262.0
T_HOT = 330.0
T_RUNAWAY_GUARD = 355.0
ULLAGE_COOL = 225.0
DAWN_RESERVE = 0.30


def step_site(telem, mem):
    t_bus = telem.get("bus_temp_k", 290.0)
    batt = telem.get("battery_pct", 1.0)
    cmd = {"enabled": True, "duty_cycle": 1.0, "heater_kw": 0.0, "cryocooler_kw": 0.0,
           "coolant_loop": "dual", "edac_scrub": telem.get("edac_seu_count", 0) > 0}

    # 1. radiation latch-up first
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        mem["power_cycles"] = mem.get("power_cycles", 0) + 1
        if t_bus < T_HEAT_ON:
            cmd["heater_kw"] = 20.0
        return cmd

    # 2. debris conjunction
    if telem.get("collision_risk_pct", 0.0) > 1.2:
        cmd["evade_conjunction"] = True

    # 3. power management
    duty = 1.0
    cme = telem.get("cme_eta_ticks", -1.0)
    if telem.get("flare_active", False) or (cme >= 0.0 and cme <= 2.0):
        duty = 0.15
    flux = telem.get("solar_flux", 1.0)
    if flux < 0.05:
        # night: spend only what keeps DAWN_RESERVE at sunrise
        ticks_left = max(1.0, telem.get("ticks_to_lighting_change", 10.0))
        cap = max(1.0, telem.get("battery_cap_kwh", 1.0))
        spare_kwh = (batt - DAWN_RESERVE) * cap
        base = telem.get("base_draw_kw", 0.0)
        full = max(1.0, telem.get("full_duty_draw_kw", 1.0))
        # kWh per tick available for duty above base load; 8.64 h per tick
        per_tick_kw = spare_kwh / (ticks_left * 8.64) - base
        duty = min(duty, clamp(per_tick_kw / full, 0.0, 1.0))
    if batt < 0.25:
        duty = min(duty, 0.10)
    elif batt < 0.45 and flux < 0.1:
        duty = min(duty, 0.35)

    # 4. thermal envelope
    if t_bus < T_HEAT_ON:
        cmd["heater_kw"] = clamp((T_HEAT_TARGET - t_bus) * 3.5, 5.0, 90.0)
        cmd["coolant_loop"] = "stowed"
    elif t_bus > T_HOT:
        # proportional shed: 0.45 at 330 K down to 0 at 355 K (runaway is 395 K)
        duty = min(duty, clamp(0.45 * (T_RUNAWAY_GUARD - t_bus) / (T_RUNAWAY_GUARD - T_HOT), 0.0, 0.45))
        cmd["coolant_loop"] = "dual"
    elif t_bus > T_HOT - 10.0:
        duty = min(duty, 0.7)

    # 5. cryogenic boil-off
    ull = max(telem.get("lox_ullage_kpa", 0.0), telem.get("lh2_ullage_kpa", 0.0), telem.get("lch4_ullage_kpa", 0.0))
    if ull > ULLAGE_COOL and batt > 0.20:
        cool = clamp((ull - 220.0) * 1.4, 8.0, 95.0)
        if t_bus > T_HOT - 20.0:
            cool = min(cool, 25.0)
        cmd["cryocooler_kw"] = cool

    # 6. housekeeping
    if batt > 0.50:
        if telem.get("solar_dust_coat", 0.0) > 0.12:
            cmd["eds_dust_sweep_kw"] = 12.0
        if telem.get("auger_glaze_mm", 0.0) > 0.8:
            cmd["bakeout_kw"] = 20.0
            cmd["drill_rpm"] = -40.0
    if telem.get("health", 1.0) < 0.92 and telem.get("repair_parts_needed_t", 0.0) > 0.0:
        cmd["auto_repair"] = True

    # 7. coolant-loop leak isolation (server hint: Loop-A leak -> coolant_loop=2 / loop_b).
    # A loop whose header pressure drops > 4 kPa in one tick, or that sits > 25 kPa below the other,
    # is latched as leaking; we then run only the healthy loop instead of dual.
    la = telem.get("loop_a_kpa", -1.0)
    lb = telem.get("loop_b_kpa", -1.0)
    pa = mem.get("pa", la)
    pb = mem.get("pb", lb)
    mem["pa"] = la
    mem["pb"] = lb
    iso = mem.get("iso", "")
    if la >= 0.0 and lb >= 0.0:
        a_bad = (pa - la > 4.0) or (lb - la > 25.0)
        b_bad = (pb - lb > 4.0) or (la - lb > 25.0)
        if telem.get("anomaly_code", "") == "coolant_loop":
            if la <= lb:
                a_bad = True
            else:
                b_bad = True
        if iso == "loop_b":
            if la - lb > 10.0:
                iso = "loop_a"
        elif iso == "loop_a":
            if lb - la > 10.0:
                iso = "loop_b"
        elif a_bad and not b_bad:
            iso = "loop_b"
        elif b_bad and not a_bad:
            iso = "loop_a"
        mem["iso"] = iso
    if iso != "" and cmd["coolant_loop"] != "stowed":
        cmd["coolant_loop"] = iso

    # 8. peak-temperature duty limiter: the bus swings hot/cold on alternate ticks, so reacting to the
    # current reading is too late. Track the recent peak and walk a duty cap toward a 325 K peak.
    pk = mem.get("pk", t_bus) - 4.0
    if t_bus > pk:
        pk = t_bus
    mem["pk"] = pk
    cap = mem.get("cap", 1.0)
    if pk > 345.0:
        cap = cap - 0.25
    elif pk > 330.0:
        cap = cap - 0.08
    elif pk < 315.0:
        cap = cap + 0.04
    cap = clamp(cap, 0.0, 1.0)
    mem["cap"] = cap
    duty = min(duty, cap)

    cmd["duty_cycle"] = clamp(duty, 0.0, 1.5)
    return cmd

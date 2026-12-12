# lifter_safe_v2: keep a spent upper stage controlled and cold. No compute, so no duty at all.
# v2: handle residual cryogenic propellant (SKILL 4.3 item 1): vent the stage's own residuals and
# keep cryocooler_kw inside the small radiator margin (hard cap well under ~9 kW).
import math

CRYO_CAP_KW = 6.0
ULLAGE_START_KPA = 200.0
ULLAGE_RELIEF_KPA = 285.0
BUS_WARM_K = 320.0


def num(telem, key, default):
    v = telem.get(key, default)
    if v == None:
        return default
    return v


def step_site(telem, mem):
    t = num(telem, "bus_temp_k", 300.0)
    pa = num(telem, "loop_a_kpa", 180.0)
    pb = num(telem, "loop_b_kpa", 180.0)
    loop = 3
    if pa < 90.0 and pb >= 90.0:
        loop = 2
    elif pb < 90.0 and pa >= 90.0:
        loop = 1
    risk = num(telem, "collision_risk_pct", 0.0)
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0,
           "coolant_loop": loop, "auto_repair": False, "repair_kw": 0.0,
           "edac_scrub": telem.get("edac_seu_count", 0) != 0 or telem.get("flare_active", False) == True,
           "evade_conjunction": risk > 0.8 or telem.get("in_conjunction", False) == True}
    if telem.get("sel_latched", False) == True:
        cmd["avionics_power_cycle"] = True
        return cmd
    if t < 240.0:
        cmd["heater_kw"] = clamp((250.0 - t) * 2.0, 2.0, 30.0)
        cmd["coolant_loop"] = 0
    # residual propellant
    lh2 = num(telem, "fuel_lh2_t", 0.0)
    lox = num(telem, "fuel_lox_t", 0.0)
    u_lh2 = num(telem, "lh2_ullage_kpa", 0.0)
    u_lox = num(telem, "lox_ullage_kpa", 0.0)
    ull = 0.0
    if lh2 > 0.0 and u_lh2 > ull:
        ull = u_lh2
    if lox > 0.0 and u_lox > ull:
        ull = u_lox
    # vent only our own tanks: "vent" drains node inventory first, so never vent a commodity the
    # node still holds (or whose inventory reading is missing), and never while in transit.
    if telem.get("in_transit", False) != True:
        vent = {}
        n = 0
        if lh2 > 0.0 and telem.get("inv_lh2", None) != None and telem.get("inv_lh2", 1.0) <= 0.0:
            vent["lh2"] = lh2
            n = n + 1
        if lox > 0.0 and telem.get("inv_lox", None) != None and telem.get("inv_lox", 1.0) <= 0.0:
            vent["lox"] = lox
            n = n + 1
        if n > 0:
            cmd["vent"] = vent
    # small cryocooler only while propellant remains, ullage is building and the bus has margin
    if ull > ULLAGE_START_KPA and t < BUS_WARM_K and t >= 240.0:
        gen = num(telem, "heat_gen_kw", 4.0)
        rej = num(telem, "heat_reject_kw", 15.0)
        margin = (rej - gen) / 1.15 - 2.0
        want = (ull - ULLAGE_START_KPA) / (ULLAGE_RELIEF_KPA - ULLAGE_START_KPA) * CRYO_CAP_KW
        cmd["cryocooler_kw"] = clamp(want, 0.0, clamp(margin, 0.0, CRYO_CAP_KW))
    return cmd

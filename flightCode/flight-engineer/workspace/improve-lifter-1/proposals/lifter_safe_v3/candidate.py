# lifter_safe_v3: keep a spent upper stage controlled and cold. No compute, so no duty at all.
# v3: handle residual cryogenic propellant (SKILL 4.3 item 1): vent the stage's own residuals and
# run a small cryocooler that stays inside the radiator margin (hard cap 6 kW, well under the
# ~9 kW that cooks the bus) and backs off to zero as the bus warms.
import math

CRYO_CAP_KW = 6.0
ULLAGE_START_KPA = 180.0
ULLAGE_FULL_KPA = 260.0
BUS_BACKOFF_K = 310.0
BUS_CUTOFF_K = 325.0
BATTERY_MIN_PCT = 0.3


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
    # small cryocooler only while propellant remains and ullage is building; bus temperature is
    # the margin signal: full authority below 310 K, linearly to zero at 325 K, off when cold
    # (heater active) or when the battery is low.
    if ull > ULLAGE_START_KPA and t >= 240.0 and t < BUS_CUTOFF_K:
        if num(telem, "battery_pct", 1.0) >= BATTERY_MIN_PCT:
            want = (ull - ULLAGE_START_KPA) / (ULLAGE_FULL_KPA - ULLAGE_START_KPA) * CRYO_CAP_KW
            want = clamp(want, 0.0, CRYO_CAP_KW)
            scale = clamp((BUS_CUTOFF_K - t) / (BUS_CUTOFF_K - BUS_BACKOFF_K), 0.0, 1.0)
            cmd["cryocooler_kw"] = want * scale
    return cmd

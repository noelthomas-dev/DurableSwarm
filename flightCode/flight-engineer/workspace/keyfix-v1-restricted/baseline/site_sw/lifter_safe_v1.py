# lifter_safe_v1: keep a spent upper stage controlled and cold. No compute, so no duty at all.
import math


def step_site(telem, mem):
    t = telem.get("bus_temp_k", 300.0)
    if t == None:
        t = 300.0
    pa = telem.get("loop_a_kpa", 180.0)
    pb = telem.get("loop_b_kpa", 180.0)
    if pa == None:
        pa = 180.0
    if pb == None:
        pb = 180.0
    loop = 3
    if pa < 90.0 and pb >= 90.0:
        loop = 2
    elif pb < 90.0 and pa >= 90.0:
        loop = 1
    risk = telem.get("collision_risk_pct", 0.0)
    if risk == None:
        risk = 0.0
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
    return cmd

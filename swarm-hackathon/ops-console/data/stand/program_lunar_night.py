# OPS-CONSOLE SITE SAFETY TEMPLATE (authority L0, onboard). Generated per site by ops-console/onboard/gen.py.
# Strict real-server grammar: no docstrings, no tuples, no is/lambda/class/try/with, no methods except .get.
# Event log: mem["log"] is a bounded ring dict {key: [tick, code, value]} (keys from params; no list "+" on the real VM)
# Codes:
#  1 BOOT  2 NEW_PROGRAM  3 FLARE_SAFE_ON  4 FLARE_SAFE_OFF  5 SHED(level)  6 RESTORE(level)
#  7 COMMS_LOST  8 COMMS_BACK(ticks lost)  9 HOLD_PLAN  10 SEL_POWER_CYCLE  11 EVADE  12 HOT  13 COLD
#  14 BUDGET_CAP

def params():
    return {"ver": 1, "site": "stand-lunar_night", "plan": {"id": 0, "duty": 1.0, "recipe": "", "extract": ""}, "max_duty": 1.0, "plan_expires_tick": 10000000, "comms_loss_ticks": 3, "hold_duty": 0.5, "cme_lead_ticks": 2.0, "flare_duty": 0.15, "shed_order": ["industry", "dust_sweep", "bakeout", "repair", "cryocooler", "heater"], "shed_batt": [0.45, 0.35, 0.28, 0.22, 0.16, 0.1], "night_pre_shed_batt": 0.7, "hyst": 0.06, "cryo_min_kw": 10.0, "log_cap": 32, "log_keys": ["L00", "L01", "L02", "L03", "L04", "L05", "L06", "L07", "L08", "L09", "L10", "L11", "L12", "L13", "L14", "L15", "L16", "L17", "L18", "L19", "L20", "L21", "L22", "L23", "L24", "L25", "L26", "L27", "L28", "L29", "L30", "L31"]}


def log_event(mem, tick, code, val):
    keys = mem["lk"]
    i = mem["li"]
    lg = mem["log"]
    lg[keys[i]] = [tick, code, val]
    mem["log"] = lg
    i = i + 1
    if i >= len(keys):
        i = 0
    mem["li"] = i
    mem["ln"] = mem["ln"] + 1
    return 0


def init_mem(mem, p):
    mem["log"] = {}
    mem["lk"] = p["log_keys"]
    mem["li"] = 0
    mem["ln"] = 0
    mem["ver"] = p["ver"]
    mem["shed"] = 0
    mem["comms"] = 1
    mem["lost_t"] = -1
    mem["hold"] = 0
    mem["flare"] = 0
    mem["hot"] = 0
    return 0


def step_site(telem, mem):
    p = params()
    t = telem.get("tick", 0)
    if mem.get("log", None) == None:
        init_mem(mem, p)
        log_event(mem, t, 1, p["ver"])
    elif mem.get("ver", -1) != p["ver"]:
        mem["ver"] = p["ver"]
        log_event(mem, t, 2, p["ver"])
    plan = p["plan"]
    duty = min(plan["duty"], p["max_duty"])
    if plan["duty"] > p["max_duty"] and mem.get("bc", 0) == 0:
        mem["bc"] = 1
        log_event(mem, t, 14, p["max_duty"])
    cmd = {"enabled": True, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": "dual",
           "edac_scrub": telem.get("edac_seu_count", 0) > 0}
    if plan["recipe"] != "":
        cmd["recipe"] = plan["recipe"]
    if plan["extract"] != "":
        cmd["extract_target"] = plan["extract"]

    # comms: blackout hint from telem, or the plan's validity window ran out (no fresh upload)
    link = telem.get("link_tier", "")
    lost = telem.get("in_conjunction", False) or link == "occluded_blackout" or t > p["plan_expires_tick"]
    if lost and mem["comms"] == 1:
        mem["comms"] = 0
        mem["lost_t"] = t
        log_event(mem, t, 7, 0)
    elif (not lost) and mem["comms"] == 0:
        mem["comms"] = 1
        mem["hold"] = 0
        log_event(mem, t, 8, t - mem["lost_t"])
    if lost and mem["hold"] == 0 and t - mem["lost_t"] >= p["comms_loss_ticks"]:
        mem["hold"] = 1
        log_event(mem, t, 9, plan["id"])
    if mem["hold"] == 1:
        duty = min(duty, p["hold_duty"])

    # solar flare / CME safe mode
    eta = telem.get("cme_eta_ticks", -1.0)
    flare = telem.get("flare_active", False) or (eta >= 0.0 and eta <= p["cme_lead_ticks"])
    if flare and mem["flare"] == 0:
        mem["flare"] = 1
        log_event(mem, t, 3, eta)
    elif (not flare) and mem["flare"] == 1:
        mem["flare"] = 0
        log_event(mem, t, 4, 0)
    if flare:
        duty = min(duty, p["flare_duty"])
        cmd["edac_scrub"] = True

    # brownout: shed loads in the EECOM priority order
    batt = telem.get("battery_pct", 1.0)
    th = p["shed_batt"]
    order = p["shed_order"]
    lvl = 0
    for i in range(len(th)):
        if batt < th[i]:
            lvl = i + 1
    if telem.get("solar_flux", 1.0) < 0.1 and batt < p["night_pre_shed_batt"] and lvl < len(th):
        lvl = lvl + 1
    if telem.get("last_power_ratio", 1.0) < 0.95 and lvl < 1:
        lvl = 1
    cur = mem["shed"]
    if lvl > cur:
        mem["shed"] = lvl
        log_event(mem, t, 5, lvl)
    elif lvl < cur:
        if batt >= th[cur - 1] + p["hyst"]:
            mem["shed"] = cur - 1
            log_event(mem, t, 6, cur - 1)
    cut = {}
    for i in range(mem["shed"]):
        cut[order[i]] = True
    if cut.get("industry", False):
        duty = 0.0

    # thermal envelope 245..335 K (freeze < 218 K, runaway > 395 K)
    t_bus = telem.get("bus_temp_k", 290.0)
    if t_bus < 248.0:
        heat = clamp((252.0 - t_bus) * 3.5, 5.0, 90.0)
        if cut.get("heater", False):
            heat = clamp((226.0 - t_bus) * 3.5, 0.0, 40.0)
        cmd["heater_kw"] = heat
        cmd["coolant_loop"] = "stowed"
        if mem["hot"] != -1:
            mem["hot"] = -1
            log_event(mem, t, 13, t_bus)
    elif t_bus > 332.0:
        duty = min(duty, 0.45 if t_bus < 360.0 else 0.0)
        if mem["hot"] != 1:
            mem["hot"] = 1
            log_event(mem, t, 12, t_bus)
    else:
        mem["hot"] = 0

    # cryo ullage before 285 kPa relief venting
    ull = max(telem.get("lox_ullage_kpa", 0.0), telem.get("lh2_ullage_kpa", 0.0), telem.get("lch4_ullage_kpa", 0.0))
    if ull > 225.0 and batt > 0.30 and t_bus < 340.0:
        cryo = clamp((ull - 220.0) * 1.4, 8.0, 95.0)
        if cut.get("cryocooler", False):
            cryo = min(cryo, p["cryo_min_kw"]) if ull > 265.0 else 0.0
        cmd["cryocooler_kw"] = cryo

    # optional loads (never in flare / never once shed)
    if not flare:
        if telem.get("solar_dust_coat", 0.0) > 0.12 and batt > 0.50 and not cut.get("dust_sweep", False):
            cmd["eds_dust_sweep_kw"] = 12.0
        if telem.get("auger_glaze_mm", 0.0) > 0.8 and batt > 0.50 and not cut.get("bakeout", False):
            cmd["bakeout_kw"] = 20.0
            cmd["drill_rpm"] = -40.0
    rep = telem.get("health", 1.0) < 0.92 and telem.get("repair_parts_needed_t", 0.0) > 0.0
    cmd["auto_repair"] = rep and not cut.get("repair", False)

    if telem.get("collision_risk_pct", 0.0) > 1.2:
        cmd["evade_conjunction"] = True
        log_event(mem, t, 11, telem.get("collision_risk_pct", 0.0))

    cmd["duty_cycle"] = clamp(duty, 0.0, 1.5)

    # radiation latch-up last: always clear it (latched actuators would sit at full draw)
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        log_event(mem, t, 10, 0)
    return cmd

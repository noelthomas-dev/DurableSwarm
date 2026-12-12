# OPS-CONSOLE SITE SAFETY TEMPLATE (authority L0, onboard). Generated per site by ops-console/onboard/gen.py.
# Real-VM semantics learned on the paid stand: helper functions receive COPIES of dict args (mutations are
# lost), and "+" only works on numbers. So: one entry function, no list concat, mem written inline only.
# Strict real-server grammar: no docstrings, no tuples, no is/lambda/class/try/with, no methods except .get.
# Event log: mem["log"] is a bounded ring dict {key: [tick, code, value]} (keys from params; no list "+" on the real VM)
# Codes:
#  1 BOOT  2 NEW_PROGRAM  3 FLARE_SAFE_ON  4 FLARE_SAFE_OFF  5 SHED(level)  6 RESTORE(level)
#  7 COMMS_LOST  8 COMMS_BACK(ticks lost)  9 HOLD_PLAN  10 SEL_POWER_CYCLE  11 EVADE  12 HOT  13 COLD
#  14 BUDGET_CAP

def params():
    return {"ver": 1, "site": "asm_starter_lifter_1", "plan": {"id": 0, "duty": 1.0, "recipe": "", "extract": ""}, "max_duty": 1.0, "plan_expires_tick": 10000000, "comms_loss_ticks": 3, "hold_duty": 0.5, "cme_lead_ticks": 2.0, "flare_duty": 0.15, "shed_order": ["industry", "dust_sweep", "bakeout", "repair", "cryocooler", "heater"], "shed_batt": [0.45, 0.35, 0.28, 0.22, 0.16, 0.1], "night_pre_shed_batt": 0.7, "hyst": 0.06, "cryo_min_kw": 10.0, "log_cap": 32, "log_keys": ["L00", "L01", "L02", "L03", "L04", "L05", "L06", "L07", "L08", "L09", "L10", "L11", "L12", "L13", "L14", "L15", "L16", "L17", "L18", "L19", "L20", "L21", "L22", "L23", "L24", "L25", "L26", "L27", "L28", "L29", "L30", "L31"], "ev_keys": ["E0", "E1", "E2", "E3", "E4", "E5", "E6", "E7"]}


def step_site(telem, mem):
    p = params()
    t = telem.get("tick", 0)
    ev = {}
    ek = p["ev_keys"]
    ne = 0
    if mem.get("log", None) == None:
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
        mem["bc"] = 0
        ev[ek[ne]] = [t, 1, p["ver"]]
        ne = ne + 1
    elif mem.get("ver", -1) != p["ver"]:
        mem["ver"] = p["ver"]
        ev[ek[ne]] = [t, 2, p["ver"]]
        ne = ne + 1
    plan = p["plan"]
    duty = min(plan["duty"], p["max_duty"])
    if plan["duty"] > p["max_duty"] and mem["bc"] == 0:
        mem["bc"] = 1
        if ne < 8:
            ev[ek[ne]] = [t, 14, p["max_duty"]]
            ne = ne + 1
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
        if ne < 8:
            ev[ek[ne]] = [t, 7, 0]
            ne = ne + 1
    elif (not lost) and mem["comms"] == 0:
        mem["comms"] = 1
        mem["hold"] = 0
        if ne < 8:
            ev[ek[ne]] = [t, 8, t - mem["lost_t"]]
            ne = ne + 1
    if lost and mem["hold"] == 0 and t - mem["lost_t"] >= p["comms_loss_ticks"]:
        mem["hold"] = 1
        if ne < 8:
            ev[ek[ne]] = [t, 9, plan["id"]]
            ne = ne + 1
    if mem["hold"] == 1:
        duty = min(duty, p["hold_duty"])

    # solar flare / CME safe mode
    eta = telem.get("cme_eta_ticks", -1.0)
    flare = telem.get("flare_active", False) or (eta >= 0.0 and eta <= p["cme_lead_ticks"])
    if flare and mem["flare"] == 0:
        mem["flare"] = 1
        if ne < 8:
            ev[ek[ne]] = [t, 3, eta]
            ne = ne + 1
    elif (not flare) and mem["flare"] == 1:
        mem["flare"] = 0
        if ne < 8:
            ev[ek[ne]] = [t, 4, 0]
            ne = ne + 1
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
        if ne < 8:
            ev[ek[ne]] = [t, 5, lvl]
            ne = ne + 1
    elif lvl < cur:
        if batt >= th[cur - 1] + p["hyst"]:
            mem["shed"] = cur - 1
            if ne < 8:
                ev[ek[ne]] = [t, 6, cur - 1]
                ne = ne + 1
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
            if ne < 8:
                ev[ek[ne]] = [t, 13, t_bus]
                ne = ne + 1
    elif t_bus > 332.0:
        duty = min(duty, 0.45 if t_bus < 360.0 else 0.0)
        if mem["hot"] != 1:
            mem["hot"] = 1
            if ne < 8:
                ev[ek[ne]] = [t, 12, t_bus]
                ne = ne + 1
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
        if ne < 8:
            ev[ek[ne]] = [t, 11, telem.get("collision_risk_pct", 0.0)]
            ne = ne + 1

    cmd["duty_cycle"] = clamp(duty, 0.0, 1.5)

    # radiation latch-up last: always clear it (latched actuators would sit at full draw)
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        if ne < 8:
            ev[ek[ne]] = [t, 10, 0]
            ne = ne + 1
    # flush this tick's events into the bounded ring (all mem writes inline: helper calls get COPIES on the real VM)
    lg = mem["log"]
    keys = mem["lk"]
    li = mem["li"]
    for j in range(ne):
        lg[keys[li]] = ev[ek[j]]
        li = li + 1
        if li >= len(keys):
            li = 0
    mem["log"] = lg
    mem["li"] = li
    mem["ln"] = mem["ln"] + ne
    return cmd

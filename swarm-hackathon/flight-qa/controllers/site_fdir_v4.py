# site_fdir_v4: autonomous orbital-site controller (step_site), built from our real failures.
#
# What killed our 6 compute buses (real data, ticks 1382-1729) and what v4 does about each:
#  - Coolant Loop-A leak, then both loops lost -> runaway even at duty 0.  v4: watch both loop pressures every
#    tick, isolate a leaking loop early, cap duty to what the remaining cooling can carry, safe-mode before 395 K.
#  - Wear ~0.55%/tick at every temperature.  v4: auto_repair whenever health < 0.985 (needs co-located parts).
#  - Bang-bang thermal control oscillated (readings alternate sunlit peak / umbra low each tick), and v3's ratchet
#    starved duty to 0.  v4: control on the max of the last two readings (the true peak), bounded PI with a floor.
#  - VmError latches actuators at FULL power.  v4: one top-level function, every telem read via .get() with a
#    default, no tuples, no list '+', no helper functions (helpers get copies of mem on the real VM).
# Priority: survive > repair > revenue. No ground contact is assumed (comms lag / passes): all reflexes are local.

T_TARGET = 322.0
T_HIGH = 340.0
T_SAFE = 372.0
T_COLD = 245.0
LOOP_OK = 160.0
LOOP_DEAD = 70.0
DROP_LEAK = 4.0
GAP_LEAK = 25.0


def step_site(telem, mem):
    tk = telem.get("tick", 0)
    t_now = telem.get("bus_temp_k", None)
    if t_now == None:
        t_now = mem.get("t_last", 300.0)
    t_prev = mem.get("t_last", t_now)
    mem["t_last"] = t_now
    t_pk = max(t_now, t_prev)
    t_lo = min(t_now, t_prev)
    health = telem.get("health", 1.0)
    if health == None:
        health = mem.get("h_last", 1.0)
    mem["h_last"] = health
    batt = telem.get("battery_pct", 1.0)
    if batt == None:
        batt = 1.0
    flux = telem.get("solar_flux", 1.0)
    if flux == None:
        flux = 1.0
    seu = telem.get("edac_seu_count", 0)
    if seu == None:
        seu = 0
    risk = telem.get("collision_risk_pct", 0.0)
    if risk == None:
        risk = 0.0

    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": "dual",
           "edac_scrub": seu > 0, "auto_repair": health < 0.985}

    # 1. radiation latch-up: power cycle now, nothing else matters this tick
    if telem.get("sel_latched", False) == True:
        cmd["avionics_power_cycle"] = True
        mem["sel_n"] = mem.get("sel_n", 0) + 1
        return cmd

    # 2. debris conjunction
    if risk > 1.2 or telem.get("in_conjunction", False) == True:
        cmd["evade_conjunction"] = True

    # 3. coolant loop health: remember last pressures (sensor dropouts reuse the last good value)
    la = telem.get("loop_a_kpa", None)
    lb = telem.get("loop_b_kpa", None)
    if la == None:
        la = mem.get("la", 240.0)
    if lb == None:
        lb = mem.get("lb", 240.0)
    pa = mem.get("la", la)
    pb = mem.get("lb", lb)
    mem["la"] = la
    mem["lb"] = lb
    bad_a = mem.get("bad_a", False)
    bad_b = mem.get("bad_b", False)
    if pa - la > DROP_LEAK or lb - la > GAP_LEAK or la < LOOP_OK:
        bad_a = True
    if pb - lb > DROP_LEAK or la - lb > GAP_LEAK or lb < LOOP_OK:
        bad_b = True
    if telem.get("anomaly_code", "") == "coolant_loop":
        if la <= lb:
            bad_a = True
        else:
            bad_b = True
    mem["bad_a"] = bad_a
    mem["bad_b"] = bad_b
    dead_a = la < LOOP_DEAD
    dead_b = lb < LOOP_DEAD
    loop_cap = 1.0
    if bad_a and not bad_b:
        cmd["coolant_loop"] = "loop_b"
        loop_cap = 0.55
    elif bad_b and not bad_a:
        cmd["coolant_loop"] = "loop_a"
        loop_cap = 0.55
    elif bad_a and bad_b:
        cmd["coolant_loop"] = "dual"
        loop_cap = 0.35
        if dead_a and dead_b:
            loop_cap = 0.0

    # 4. thermal duty: bounded PI on the true peak (max of the last two readings), with feed-forward cap
    duty = mem.get("duty", 0.6)
    integ = mem.get("integ", 0.0)
    err = T_TARGET - t_pk
    integ = clamp(integ + err * 0.002, -0.5, 0.3)
    duty = clamp(duty + err * 0.012 + integ * 0.05, 0.0, 1.0)
    if t_pk > T_HIGH:
        duty = min(duty, mem.get("duty", 0.6) * 0.6)
    duty = min(duty, loop_cap)
    if t_pk > T_SAFE or health < 0.25:
        duty = 0.0
        integ = -0.2
    if t_pk < 300.0 and loop_cap > 0.0 and duty < 0.25:
        duty = 0.25
        duty = min(duty, loop_cap)
    mem["duty"] = duty
    mem["integ"] = integ

    # 5. cold side: heater + stow coolant before the 218 K freeze cliff (-30% health/tick)
    if t_lo < T_COLD:
        cmd["heater_kw"] = clamp((T_COLD + 10.0 - t_lo) * 4.0, 5.0, 120.0)
        cmd["coolant_loop"] = "stowed"

    # 6. space weather / power
    cme = telem.get("cme_eta_ticks", -1.0)
    if cme == None:
        cme = -1.0
    if telem.get("flare_active", False) == True or (cme >= 0.0 and cme <= 2.0):
        duty = min(duty, 0.15)
    # (LEO: an empty battery at the end of umbra is normal; shortfall only lowers power_ratio. Shed only in a
    # true long night, i.e. no sun at all, so lunar/surface sites keep the cookbook behaviour.)
    if batt < 0.15 and flux < 0.05:
        duty = min(duty, 0.10)

    # 7. cryo boil-off, sized down when hot (cooler dumps 1.15x its power into our own bus)
    u1 = telem.get("lox_ullage_kpa", 0.0)
    u2 = telem.get("lh2_ullage_kpa", 0.0)
    u3 = telem.get("lch4_ullage_kpa", 0.0)
    if u1 == None:
        u1 = 0.0
    if u2 == None:
        u2 = 0.0
    if u3 == None:
        u3 = 0.0
    ull = max(u1, u2, u3)
    if ull > 225.0 and batt > 0.2:
        cool = clamp((ull - 220.0) * 1.4, 8.0, 95.0)
        if t_pk > 330.0:
            cool = min(cool, 20.0)
        cmd["cryocooler_kw"] = cool

    # 8. black-box log for the ground (event count + last event; top-level mem writes only)
    ev = ""
    if bad_a and not mem.get("log_a", False):
        ev = "isoA"
        mem["log_a"] = True
    if bad_b and not mem.get("log_b", False):
        ev = "isoB"
        mem["log_b"] = True
    if t_pk > T_SAFE:
        ev = "safe"
    if ev != "":
        mem["ev_n"] = mem.get("ev_n", 0) + 1
        mem["ev_last"] = [tk, ev, t_pk]

    cmd["duty_cycle"] = clamp(duty, 0.0, 1.0)
    return cmd

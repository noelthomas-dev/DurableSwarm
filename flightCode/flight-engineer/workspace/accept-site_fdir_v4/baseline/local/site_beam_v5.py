# site_beam_v5 (= site_probe_v5 + P9 cryocooler gate): site_fdir_v4 (flight-qa) + fuzz-found fixes. No docstring. One scalar-only helper.
# P1 num(): None/NaN/inf/string/out-of-range sensor -> last-known-good (v4 crashed or trusted them).
# P2 bus temp invalid or frozen -> blind mode: hold duty, cap 0.5, no cold-side actions (v4 read 0 K as cold,
#    stowed the radiators and ran heater + full duty -> 395 K).
# P3 cold side never stows the radiators at high duty (v4 fried itself at tick 0 from a 240 K start).
# P4 both loops degraded -> pick the best of dual/loop_a/loop_b/stowed from pressures, feed-forward duty cap;
#    both dead -> stowed, duty ramps from 0 only while the measured peak stays cool (closed loop).
# P5 evade and correct coolant mode are still commanded on a latch-up tick; unknown sel reading -> periodic cycle.
# P6 a loop flagged bad by a glitch is cleared after 6 steady ticks at full pressure.

T_TARGET = 322.0
T_HIGH = 340.0
T_SAFE = 372.0
T_COLD = 245.0
LOOP_OK = 160.0
LOOP_DEAD = 70.0
DROP_LEAK = 4.0
GAP_LEAK = 25.0


def num(v, d, lo, hi):
    if v == None:
        return d
    if v * 0 != 0:
        return d
    if v < lo or v > hi:
        return d
    return v


def step_site(telem, mem):
    tk = num(telem.get("tick", 0), 0, 0, 1000000000.0)
    t_prev = mem.get("t_last", 300.0)
    t_now = num(telem.get("bus_temp_k", None), -1.0, 150.0, 650.0)
    same = 0
    if t_now == mem.get("t_raw", -2.0):
        same = mem.get("same", 0) + 1
    mem["same"] = same
    mem["t_raw"] = t_now
    blind = t_now < 0.0 or same >= 3
    if blind:
        t_now = t_prev
    if not mem.get("t_init", False):
        t_prev = t_now
        mem["t_init"] = True
    mem["t_last"] = t_now
    t_pk = max(t_now, t_prev)
    t_lo = min(t_now, t_prev)
    health = num(telem.get("health", None), mem.get("h_last", 1.0), 0.0, 1.0)
    mem["h_last"] = health
    batt = num(telem.get("battery_pct", 1.0), 1.0, 0.0, 1.0)
    flux = num(telem.get("solar_flux", 1.0), 1.0, 0.0, 2.0)
    seu = num(telem.get("edac_seu_count", 0), 1, 0, 1000000000.0)
    risk = num(telem.get("collision_risk_pct", 0.0), 100.0, 0.0, 100.0)

    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": "dual",
           "edac_scrub": seu > 0, "auto_repair": health < 0.985}

    # 2. debris conjunction (an unreadable risk sensor counts as a conjunction)
    if risk > 1.2 or telem.get("in_conjunction", False) == True:
        cmd["evade_conjunction"] = True

    # 3. coolant loop health: remember last pressures (bad readings reuse the last good value)
    pa = mem.get("la", 240.0)
    pb = mem.get("lb", 240.0)
    la = num(telem.get("loop_a_kpa", None), pa, 0.0, 400.0)
    lb = num(telem.get("loop_b_kpa", None), pb, 0.0, 400.0)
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
    ga = 0
    gb = 0
    if la > 225.0 and abs(pa - la) < 1.0:
        ga = mem.get("ga", 0) + 1
    if lb > 225.0 and abs(pb - lb) < 1.0:
        gb = mem.get("gb", 0) + 1
    if ga >= 6:
        bad_a = False
    if gb >= 6:
        bad_b = False
    mem["ga"] = ga
    mem["gb"] = gb
    mem["bad_a"] = bad_a
    mem["bad_b"] = bad_b
    loop_cap = 1.0
    lost = False
    sc = mem.get("sc", 0.0)
    if bad_a and not bad_b:
        cmd["coolant_loop"] = "loop_b"
        loop_cap = 0.55
    elif bad_b and not bad_a:
        cmd["coolant_loop"] = "loop_a"
        loop_cap = 0.55
    elif bad_a and bad_b:
        ea = clamp((la - 60.0) / 140.0, 0.0, 1.0)
        eb = clamp((lb - 60.0) / 140.0, 0.0, 1.0)
        best = 0.5 * (ea + eb)
        if 0.6 * ea > best:
            best = 0.6 * ea
            cmd["coolant_loop"] = "loop_a"
        if 0.6 * eb > best:
            best = 0.6 * eb
            cmd["coolant_loop"] = "loop_b"
        loop_cap = clamp(best * 1.2 - 0.06, 0.0, 0.55)
        if best < 0.16:
            lost = True
            cmd["coolant_loop"] = "stowed"
            if t_pk > 318.0 or blind:
                sc = sc * 0.5
            elif t_pk < 302.0:
                sc = min(0.15, sc + 0.03)
            loop_cap = sc
    if not lost:
        sc = 0.0
    mem["sc"] = sc

    # 1. radiation latch-up: power cycle now (evade + coolant mode stay commanded)
    sel = telem.get("sel_latched", False)
    if sel == True or (sel != False and tk % 4 == 0):
        cmd["avionics_power_cycle"] = True
        mem["sel_n"] = mem.get("sel_n", 0) + 1
        if sel == True:
            return cmd

    # 4. thermal duty: bounded PI on the true peak (max of the last two readings), with feed-forward cap
    duty = mem.get("duty", 0.6)
    integ = mem.get("integ", 0.0)
    if blind:
        duty = min(duty, 0.5)
        if num(telem.get("last_thermal_ratio", 1.0), 1.0, 0.0, 1.0) < 0.95:
            duty = duty * 0.6
    else:
        err = T_TARGET - t_pk
        integ = clamp(integ + err * 0.002, -0.5, 0.3)
        duty = clamp(duty + err * 0.012 + integ * 0.05, 0.0, 1.0)
        if t_pk > T_HIGH:
            duty = min(duty, mem.get("duty", 0.6) * 0.6)
    duty = min(duty, loop_cap)
    if t_pk > T_SAFE or health < 0.25:
        duty = 0.0
        integ = -0.2
        if lost:
            cmd["enabled"] = False
    if t_pk < 300.0 and loop_cap > 0.0 and duty < 0.25 and not blind:
        duty = 0.25
        duty = min(duty, loop_cap)
    mem["duty"] = duty
    mem["integ"] = integ

    # 5. cold side: heater before the 218 K freeze cliff; stow only in deep cold and never with high duty
    if t_lo < T_COLD and not blind and not lost:
        cmd["heater_kw"] = clamp((T_COLD + 10.0 - t_lo) * 4.0, 5.0, 60.0)
        if t_lo < 228.0:
            cmd["coolant_loop"] = "stowed"
            cmd["heater_kw"] = min(cmd["heater_kw"], 30.0)
            duty = min(duty, 0.1)

    # 6. space weather / power
    cme = num(telem.get("cme_eta_ticks", -1.0), -1.0, -1.0, 1000000.0)
    if telem.get("flare_active", False) == True or (cme >= 0.0 and cme <= 2.0):
        duty = min(duty, 0.15)
    if batt < 0.15 and flux < 0.05:
        duty = min(duty, 0.10)

    # 7. cryo boil-off, sized down when hot (cooler dumps 1.15x its power into our own bus)
    u1 = num(telem.get("lox_ullage_kpa", 0.0), 0.0, 0.0, 2000.0)
    u2 = num(telem.get("lh2_ullage_kpa", 0.0), 0.0, 0.0, 2000.0)
    u3 = num(telem.get("lch4_ullage_kpa", 0.0), 0.0, 0.0, 2000.0)
    ull = max(u1, u2, u3)
    # P9 (real stand, kessler_debris): a 95 kW cooler emptied the battery inside one 8.64 h tick (34 brownout ticks).
    #    Size the cooler to the spare solar power this tick (25 kW if the power sensors are unreadable).
    gen = num(telem.get("solar_gen_kw", -1.0), -1.0, 0.0, 100000.0)
    cool_cap = 25.0
    if gen >= 0.0:
        spare = gen - num(telem.get("base_draw_kw", 0.0), 0.0, 0.0, 100000.0) - duty * num(telem.get("full_duty_draw_kw", 0.0), 0.0, 0.0, 100000.0)
        cool_cap = clamp(0.8 * spare, 0.0, 95.0)
    pr_ok = num(telem.get("last_power_ratio", 1.0), 1.0, 0.0, 2.0) >= 0.99
    if cool_cap >= 8.0 and pr_ok and ull > 225.0 and batt > 0.5 and (not lost or t_pk < 312.0):
        cool = clamp((ull - 220.0) * 1.4, 8.0, cool_cap)
        if t_pk > 330.0 or blind or loop_cap < 0.5:
            cool = min(cool, 20.0)
        if lost:
            cool = min(cool, 10.0)
        cmd["cryocooler_kw"] = cool

    # P10 last resort (beam bus: transmitter heat does not follow duty): both loops gone and still heating -> switch the
    #     site off; it comes back on by itself once the bus is under 320 K.
    if lost and t_pk > 345.0:
        cmd["enabled"] = False

    # 8. black-box log for the ground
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

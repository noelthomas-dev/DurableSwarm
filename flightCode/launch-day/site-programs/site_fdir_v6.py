# site_fdir_v6: site_fdir_v4 plus a steady-duty mode for a two-cluster bus. No docstring, no raises.
# v4 on two clusters limit-cycles: +0.12 duty warms the bus about 36 K in one tick, the rate-led prediction
# (t + 2 x rate) then passes T_TRIP and zeroes duty, the bus cools, and it repeats (251 K / 287 K, mean duty 0.06).
# v6: when full_duty_draw_kw >= BIG_DRAW_KW (two clusters draw about 367 kW, one-cluster kits under 240 kW) the
# thermal taper and the 0.55 single-loop cap are replaced by a fixed target (BIG_TWO on two loops, BIG_ONE on one)
# with a slow trim: -0.05 above BIG_T_HI, +0.02 below BIG_T_LO once the target is reached and power is whole, and
# -0.03 when last_power_ratio < 0.97. The rate lead is ignored below BIG_T_LO (a cold bus warming up is not a
# runaway). Everything else is v4: leak isolation, latch-up, evasion, zero duty at T_ZERO or a rate-led T_TRIP,
# zero when evading above 315 K, the heat and power cuts, the +0.12 ramp, DUTY_CAP, heater and repair.
# If full_duty_draw_kw or bus_temp_k is missing, or the draw is below BIG_DRAW_KW, this program is exactly v4.
# Loop codes (server fault text "switch coolant_loop=2 to isolate" Loop-A): 0 stowed, 1 loop_a, 2 loop_b, 3 dual.
import math

T_FULL = 306.0
T_ZERO = 320.0
T_TRIP = 332.0
T_COLD = 248.0
BIG_DRAW_KW = 300.0
BIG_TWO = 0.42
BIG_TWO_MAX = 0.60
BIG_ONE = 0.30
BIG_ONE_MAX = 0.35
BIG_T_LO = 300.0
BIG_T_HI = 308.0
DUTY_CAP = 0.7    # probe: stay under the bus's power limit (0.82) so the battery never empties (v1 oscillated 269/360 K)


def rd(telem, k, d):
    v = telem.get(k, d)
    if v == None:
        return d
    return v


def step_site(telem, mem):
    t = rd(telem, "bus_temp_k", 300.0)
    batt = rd(telem, "battery_pct", 1.0)
    risk = rd(telem, "collision_risk_pct", 0.0)
    seu = rd(telem, "edac_seu_count", 0)
    flare = rd(telem, "flare_active", False)
    pa = rd(telem, "loop_a_kpa", 180.0)
    pb = rd(telem, "loop_b_kpa", 180.0)
    prev_t = mem.get("t", t)
    prev_d = mem.get("d", 0.3)
    ppa = mem.get("pa", pa)
    ppb = mem.get("pb", pb)
    mem["t"] = t
    mem["pa"] = pa
    mem["pb"] = pb

    # (c) coolant loop selection: isolate a loop that is low or decaying
    a_ok = pa >= 90.0 and (ppa - pa) < 6.0
    b_ok = pb >= 90.0 and (ppb - pb) < 6.0
    if mem.get("a_bad", 0) > 0 and pa < 150.0:
        a_ok = False
    if mem.get("b_bad", 0) > 0 and pb < 150.0:
        b_ok = False
    mem["a_bad"] = 0 if a_ok else 1
    mem["b_bad"] = 0 if b_ok else 1
    loop = 3
    if a_ok and not b_ok:
        loop = 1
    elif b_ok and not a_ok:
        loop = 2
    elif not a_ok and not b_ok:
        loop = 1 if pa > pb else 2
    one_loop = not (a_ok and b_ok)
    if t < T_COLD:
        loop = 0

    evade = risk > 0.8 or rd(telem, "in_conjunction", False)
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0,
           "coolant_loop": loop, "edac_scrub": seu > 0 or flare, "evade_conjunction": evade,
           "auto_repair": False, "repair_kw": 0.0}

    # (a) latch-up: power cycle, zero duty, keep loops + evade commanded
    if rd(telem, "sel_latched", False):
        cmd["avionics_power_cycle"] = True
        mem["d"] = 0.0
        if t < T_COLD:
            cmd["heater_kw"] = 20.0
        return cmd

    # (d) thermal: proportional cap with rate lead; 1.0 at <=306 K, 0 at >=320 K
    rate = t - prev_t
    tp = t + 2.0 * max(0.0, rate)
    fdd = telem.get("full_duty_draw_kw", None)
    big = fdd != None and fdd >= BIG_DRAW_KW and telem.get("bus_temp_k", None) != None
    if big:
        # two-cluster bus: steady target by loop count, trimmed slowly to hold BIG_T_LO..BIG_T_HI
        base = BIG_TWO
        top = BIG_TWO_MAX
        if one_loop:
            base = BIG_ONE
            top = BIG_ONE_MAX
        adj = mem.get("adj", 0.0)
        pr = rd(telem, "last_power_ratio", 1.0)
        if t > BIG_T_HI:
            adj = adj - 0.05
        elif t < BIG_T_LO and pr >= 0.97 and prev_d >= base + adj - 0.001:
            adj = adj + 0.02
        if pr < 0.97:
            adj = adj - 0.03
        adj = clamp(adj, 0.0 - base, top - base)
        mem["adj"] = adj
        duty = base + adj
        if t < BIG_T_LO:
            tp = t
    else:
        duty = clamp((T_ZERO - tp) / (T_ZERO - T_FULL), 0.0, 1.0)
        if one_loop:
            duty = min(duty, 0.55)
    if rd(telem, "last_thermal_ratio", 1.0) < 0.999:
        duty = min(duty, 0.2)
    hg = rd(telem, "heat_gen_kw", 0.0)
    hr = rd(telem, "heat_reject_kw", 0.0)
    if t > 312.0 and hg > hr * 1.02 and hr > 0.0 and prev_d > 0.0:
        duty = min(duty, prev_d * clamp(hr / hg, 0.3, 1.0))
    if t >= T_ZERO or tp >= T_TRIP:
        duty = 0.0

    # (g) power: flare/CME shed, eclipse budget, low battery
    cme = rd(telem, "cme_eta_ticks", -1.0)
    if flare or (cme >= 0.0 and cme <= 2.0):
        duty = min(duty, 0.15)
    flux = rd(telem, "solar_flux", 1.0)
    if flux < 0.05:
        left = max(1.0, rd(telem, "ticks_to_lighting_change", 10.0))
        cap = max(1.0, rd(telem, "battery_cap_kwh", 1.0))
        full = max(1.0, rd(telem, "full_duty_draw_kw", 1.0))
        kw = (batt - 0.30) * cap / (left * 8.64) - rd(telem, "base_draw_kw", 0.0)
        duty = min(duty, clamp(kw / full, 0.0, 1.0))
    if batt < 0.25:
        duty = min(duty, 0.10)
    elif batt < 0.45 and flux < 0.1:
        duty = min(duty, 0.35)
    if rd(telem, "last_power_ratio", 1.0) < 0.9:
        duty = min(duty, max(0.0, prev_d - 0.2))

    # never step up faster than +0.12/tick; drops are immediate
    duty = clamp(min(duty, prev_d + 0.12), 0.0, DUTY_CAP)
    if t >= 345.0 or evade and t > 315.0:
        duty = 0.0
    cmd["duty_cycle"] = duty
    mem["d"] = duty

    if t < T_COLD:
        cmd["heater_kw"] = clamp((256.0 - t) * 3.5, 5.0, 90.0)

    # (f) repair only when cool and powered (repair power is bus heat)
    if rd(telem, "health", 1.0) < 0.92 and t < 316.0 and batt > 0.35:
        cmd["auto_repair"] = True
        cmd["repair_kw"] = 8.0
    return cmd

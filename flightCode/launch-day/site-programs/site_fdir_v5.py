# site_fdir_v5: site_fdir_v4 with ONE change, the single-loop duty cap. No docstring, no raises.
# v4 held duty at 0.55 whenever one coolant loop was isolated. v5 lets it rise toward ONE_LOOP_MAX only while the
# loop in use is healthy (>= P_ONE_OK kPa, not decaying, judged ok), the bus is cool and not warming fast, health
# is >= 0.90 and no evasion is commanded: 0.70 at a rate-led temperature <= 298 K, falling linearly to v4's 0.55
# at 304 K (below v4's own full-duty limit T_FULL = 306 K). A missing bus_temp_k or loop pressure key, a cold
# stowed bus, or any failed guard gives exactly v4's 0.55. Every other rule is v4, byte for byte.
# Loop codes (server fault text "switch coolant_loop=2 to isolate" Loop-A): 0 stowed, 1 loop_a, 2 loop_b, 3 dual.
import math

T_FULL = 306.0
T_ZERO = 320.0
T_TRIP = 332.0
T_COLD = 248.0
ONE_LOOP_BASE = 0.55
ONE_LOOP_MAX = 0.70
T_ONE_FULL = 298.0
T_ONE_BASE = 304.0
P_ONE_OK = 150.0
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
    duty = clamp((T_ZERO - tp) / (T_ZERO - T_FULL), 0.0, 1.0)
    if one_loop:
        cap1 = ONE_LOOP_BASE
        act = 0.0
        act_ok = False
        if loop == 1:
            act = pa
            act_ok = a_ok and telem.get("loop_a_kpa", None) != None
        elif loop == 2:
            act = pb
            act_ok = b_ok and telem.get("loop_b_kpa", None) != None
        if act_ok and act >= P_ONE_OK and telem.get("bus_temp_k", None) != None and rate <= 2.0:
            if rd(telem, "health", 1.0) >= 0.90 and not evade:
                cap1 = clamp(ONE_LOOP_BASE + (ONE_LOOP_MAX - ONE_LOOP_BASE) * (T_ONE_BASE - tp) / (T_ONE_BASE - T_ONE_FULL),
                             ONE_LOOP_BASE, ONE_LOOP_MAX)
        duty = min(duty, cap1)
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

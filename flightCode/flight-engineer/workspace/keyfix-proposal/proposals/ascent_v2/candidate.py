# ascent_v2: Starter Lifter Mk-I (bp_starter_lifter_mk1) ascent to leo_return.
#
# Phase: ascent. Entry: step(telem, mem) every 0.5 s. VM rules: docs_flight-vm.txt s1 (lint: tools/lint_vm.py).
#
# Logic (in priority order each step):
#  1. Vis-viva apsides from raw telem (r_m, body_mu_m3_s2, v_radial_ms, v_tangential_ms). telem has no
#     apoapsis/periapsis helpers, so we compute them (docs_physics s4.1).
#  2. Explicit SECO: on the upper stage, cut throttle to 0.0 as soon as periapsis >= PERI_CUT with a valid
#     envelope (e < 0.22, apoapsis < 4 x target). The server never cuts engines for us.
#  3. Staging: separate Stage 1 when its fuel drops to S1_RESERVE_T (the booster's entry + landing
#     propellant; > 0.1 t is required for recovery, docs s4.3), or earlier if the vacuum-ballistic impact
#     estimate passes IMPACT_MAX_M, so the booster comes down inside the 20..680 km ASDS zone.
#  4. Fairing: jettison only above the 110 km atmosphere top. Below it the Q limit drops to 14 kPa.
#  5. Stage 1 steering = gravity turn: vertical rise, a small pitch kick, then hold the air-relative
#     flight-path angle, but never below a loft floor 90 - 80*sqrt(alt/45 km). The floor stops a strong
#     headwind from flattening the trajectory into a Max-Q failure; the AoA band keeps Q*sin(aoa) < 0.22 max Q.
#  6. Max-Q throttling: drop throttle when Q passes 75% of max_q_limit_pa and Q is still rising.
#  7. Upper stage: closed-loop guidance that drives v_radial to 0 when v_tangential reaches circular speed at
#     INSERT_ALT: vr_des = 2 (INSERT_ALT - alt) / t_go, pitch = asin(required radial accel / thrust accel).
#     While Q > 500 Pa, pitch is kept within the AoA band where Q*sin(aoa) < 0.2 * max Q.
#
# Tuned on the local RK4 twin (sim/ascent_sweep.py): 100% across dispersion seeds, payload 0..13.5 t,
# wind shear 0..30 m/s, from Cape Canaveral at azimuth 45 deg.
import math

PERI_CUT = 175000.0       # m, SECO when periapsis reaches this (min safe periapsis is 145 km)
INSERT_ALT = 205000.0     # m, upper-stage guidance target altitude
S1_RESERVE_T = 37.0       # t, stage-1 fuel kept for booster recovery
KICK_SPEED = 55.0         # m/s air speed at which the pitch kick starts
KICK_PITCH = 84.5         # deg
FAIRING_ALT = 112000.0    # m
IMPACT_MAX_M = 540000.0   # m, stage early if the booster would land beyond this (ASDS zone ends at 680 km)
# v2: the live flight computer no longer supplies body_mu_m3_s2 (KeyError at T+0, flt-41901). Ascent only
# flies from Earth, so mu is the constant; local_g_ms2 * r_m^2 was not used because its live meaning is unverified.
MU_EARTH = 3.986004418e14   # m^3/s^2


def apsides(telem):
    r = telem["r_m"]
    mu = MU_EARTH
    rb = telem["body_radius_m"]
    vr = telem["v_radial_ms"]
    vt = telem["v_tangential_ms"]
    energy = 0.5 * (vr * vr + vt * vt) - mu / r
    h = r * vt
    disc = 1.0 + 2.0 * energy * h * h / (mu * mu)
    ecc = sqrt(disc) if disc > 0.0 else 0.0
    if energy >= 0.0:
        return [1.0e12, r - rb, ecc]
    a = -mu / (2.0 * energy)
    return [a * (1.0 + ecc) - rb, a * (1.0 - ecc) - rb, ecc]


def step(telem, mem):
    alt = telem["alt_m"]
    q = telem["dyn_pressure_pa"]
    max_q = telem["max_q_limit_pa"]
    stage = telem["stage_idx"]
    vr = telem["v_radial_ms"]
    aps = apsides(telem)
    apo = aps[0]
    peri = aps[1]
    ecc = aps[2]
    target = telem.get("target_alt_m", 400000.0)

    # 2. explicit SECO
    if stage >= 1 or mem.get("seco", False):
        if mem.get("seco", False) or (peri >= PERI_CUT and ecc < 0.22 and apo < 4.0 * target):
            mem["seco"] = True
            return {"throttle": 0.0, "pitch_deg": 0.0}

    cmd = {"throttle": 1.0, "pitch_deg": 90.0}

    # 3. staging
    # vacuum ballistic estimate of where Stage 1 would come down if we separated now
    g0 = telem["local_g_ms2"]
    t_fall = (vr + sqrt(max(0.0, vr * vr + 2.0 * g0 * max(alt, 0.0)))) / g0
    impact = telem["downrange_m"] + telem["v_rel_tangential_ms"] * t_fall
    if stage == 0 and (telem["stage_fuel_t"] <= S1_RESERVE_T or (alt > 30000.0 and impact >= IMPACT_MAX_M)):
        cmd["stage_sep"] = True
        mem["sep_t"] = telem["t"]
        stage = 1

    # 4. fairing
    if telem["fairing_attached"] and alt > FAIRING_ALT:
        cmd["fairing_jettison"] = True

    if stage == 0:
        # 5. gravity turn on the air-relative flight-path angle
        v_air = telem["v_air_ms"]
        v_air_t = telem["v_rel_tangential_ms"] - telem["wind_shear_ms"]
        if v_air < KICK_SPEED:
            pitch = 90.0
        elif v_air < 160.0:
            pitch = KICK_PITCH
        else:
            fpa = degrees(atan2(vr, v_air_t))
            # loft floor keeps the turn from flattening in a strong headwind
            floor = clamp(90.0 - 80.0 * sqrt(alt / 45000.0), 12.0, KICK_PITCH)
            pitch = clamp(max(fpa, floor), 12.0, KICK_PITCH)
            if q > 2000.0:
                max_aoa = degrees(asin(min(1.0, 0.22 * max_q / q)))
                pitch = clamp(pitch, fpa - max_aoa, fpa + max_aoa)
        # 6. max-Q bucket
        last_q = mem.get("last_q", 0.0)
        mem["last_q"] = q
        thr = mem.get("thr", 1.0)
        if q > 0.75 * max_q and q >= last_q:
            thr = thr - 0.05
        elif q < 0.65 * max_q:
            thr = thr + 0.05
        thr = clamp(thr, 0.55, 1.0)
        mem["thr"] = thr
        cmd["throttle"] = thr
        cmd["pitch_deg"] = pitch
        return cmd

    # 7. upper-stage guidance: drive v_radial to 0 exactly when v_tangential reaches circular speed
    r = telem["r_m"]
    vt = telem["v_tangential_ms"]
    mu = MU_EARTH
    g_net = telem["local_g_ms2"] - vt * vt / r
    a_thr = telem["max_thrust_kn"] / telem["mass_t"]
    if a_thr <= 0.0:
        return {"throttle": 1.0, "pitch_deg": 0.0}
    v_circ = sqrt(mu / (telem["body_radius_m"] + INSERT_ALT))
    t_go = max(10.0, (v_circ - vt) / a_thr)
    vr_des = clamp(2.0 * (INSERT_ALT - alt) / t_go, -150.0, 600.0)
    a_r = (vr_des - vr) / 12.0 + g_net
    s = clamp(a_r / a_thr, -0.6, 0.95)
    pitch = degrees(asin(s))
    # aero-load guard while still in the air: keep Q*sin(aoa) under 20% of max Q
    if q > 500.0:
        fpa = degrees(atan2(vr, telem["v_rel_tangential_ms"] - telem["wind_shear_ms"]))
        max_aoa = degrees(asin(min(1.0, 0.20 * max_q / q)))
        pitch = clamp(pitch, fpa - max_aoa, fpa + max_aoa)
    cmd["pitch_deg"] = clamp(pitch, -89.0, 89.0)
    cmd["throttle"] = 1.0
    # safety: never keep burning past circular speed with a valid periapsis
    if vt > 1.03 * v_circ and peri > 150000.0:
        mem["seco"] = True
        return {"throttle": 0.0, "pitch_deg": 0.0}
    return cmd

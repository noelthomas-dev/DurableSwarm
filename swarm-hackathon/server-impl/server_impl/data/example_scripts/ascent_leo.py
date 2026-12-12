# Ascent to a ~200 km LEO for bp_starter_lifter_mk1 (VM-legal Python subset).
# - vertical rise, then a pitch program through max-Q with a throttle bucket
# - Stage 1 separation with a recovery reserve (MEM key s1_reserve_t)
# - fairing jettison above the sensible atmosphere
# - closed-loop upper-stage climb-rate guidance, explicit vis-viva SECO
import math

S1_RESERVE_T = 45.0      # leave fuel in Stage 1 for booster_landing (0.0 = expend)
PERI_TARGET_M = 152000.0
ALT_TARGET_M = 200000.0


def apsides(telem):
    r = telem["r_m"]
    mu = telem["body_mu_m3_s2"]
    rb = telem["body_radius_m"]
    vr = telem["v_radial_ms"]
    vt = telem["v_tangential_ms"]
    energy = 0.5 * (vr * vr + vt * vt) - mu / r
    h = r * vt
    disc = 1.0 + 2.0 * energy * h * h / (mu * mu)
    ecc = math.sqrt(disc) if disc > 0.0 else 0.0
    if energy >= 0.0:
        return 1.0e12, r - rb, ecc
    a = -mu / (2.0 * energy)
    return a * (1.0 + ecc) - rb, a * (1.0 - ecc) - rb, ecc


def step(telem, mem):
    alt = telem["alt_m"]
    q = telem["dyn_pressure_pa"]
    qmax = telem["max_q_limit_pa"]
    vr = telem["v_radial_ms"]
    apo, peri, ecc = apsides(telem)

    if mem.get("seco", False):
        return {"throttle": 0.0, "pitch_deg": 0.0}
    if peri >= PERI_TARGET_M and ecc < 0.2 and telem["stage_idx"] >= 1:
        mem["seco"] = True
        return {"throttle": 0.0, "pitch_deg": 0.0}

    sep = False
    if telem["stage_idx"] == 0 and telem["stage_fuel_t"] <= S1_RESERVE_T + 0.01:
        sep = True
    jett = telem["fairing_attached"] and alt > 100000.0 and q < 20.0

    if telem["stage_idx"] == 0:
        if alt < 1500.0:
            pitch = 90.0
        elif alt < 60000.0:
            frac = (alt - 1500.0) / 58500.0
            pitch = 89.0 - 62.0 * pow(frac, 0.65)
        else:
            pitch = 25.0
        throttle = 1.0
        if q > 0.80 * qmax:
            throttle = 0.6
        return {"throttle": throttle, "pitch_deg": pitch, "stage_sep": sep, "fairing_jettison": jett}

    # upper stage: feed-forward pitch that cancels effective gravity plus a
    # climb-rate loop that arrives at ALT_TARGET_M with zero vertical speed
    r = telem["r_m"]
    vt = telem["v_tangential_ms"]
    g_eff = telem["local_g_ms2"] - vt * vt / r
    a_thr = telem["max_thrust_kn"] / max(telem["mass_t"], 0.001)
    dh = ALT_TARGET_M - alt
    if dh > 0.0:
        vr_des = 0.85 * math.sqrt(2.0 * max(g_eff, 0.3) * dh)
    else:
        vr_des = dh / 30.0
    ff = 0.0
    if a_thr > 0.1:
        ff = math.degrees(math.asin(clamp(g_eff / a_thr, -0.9, 0.9)))
    pitch = clamp(ff + 0.04 * (vr_des - vr), -30.0, 60.0)
    return {"throttle": 1.0, "pitch_deg": pitch, "fairing_jettison": jett}

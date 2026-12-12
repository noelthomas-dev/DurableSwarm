# Powered descent lander (Moon / Mars / microgravity): track a sink-rate profile,
# null horizontal speed, respect the 0.32 deep-throttle floor (coast below it),
# arm anchor_grapple below 40 m (mandatory on microgravity bodies).
import math
def step(telem, mem):
    vr = telem["v_radial_ms"]
    vh = telem["v_rel_tangential_ms"]
    alt = telem["alt_m"]
    g = telem["local_g_ms2"]
    n = telem["engine_count"]
    one = telem["single_engine_thrust_kn"] / telem["mass_t"]
    vr_des = -clamp(alt / 25.0, 1.0, 80.0)
    ah = clamp(vh / 8.0, -0.6 * one * n, 0.6 * one * n)
    av = g + (vr_des - vr) * 1.0
    a = math.sqrt(ah * ah + max(av, 0.0) * max(av, 0.0))
    eng = 1
    if a > one:
        eng = n
    amax = one * eng
    pitch = math.degrees(math.atan2(max(av, 0.0), -ah))
    if a < 0.32 * amax:
        return {"throttle": 0.0, "pitch_deg": pitch, "anchor_grapple": alt < 40.0}
    return {"throttle": clamp(a / amax, 0.32, 1.0), "pitch_deg": pitch, "active_engines": eng, "anchor_grapple": alt < 40.0}

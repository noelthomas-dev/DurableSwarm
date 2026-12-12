# lunar_descent_v1: powered descent from low lunar orbit periapsis to touchdown (phase powered_descent).
#
# Return keys (docs_flight-vm s2.2): throttle 0 | 0.32..1, pitch_deg -180..180 (omitted = +90, NOT retrograde),
# divert_cmd_ms 0..12, anchor_grapple (mandatory below 40 m when g0 < 0.05 m/s^2).
# Success (docs_physics s4.3): touchdown <= 7.5 m/s (g0 >= 0.05), effective slope <= 28 deg.
#
# Logic:
#  1. Braking: full throttle. Split the thrust between killing horizontal speed (retrograde) and holding
#     a vertical-speed target vr_des = -alt / t_go, where t_go = v_horizontal / a_max. The vertical share
#     covers gravity minus centrifugal relief (v_t^2 / r), so we never drop faster than planned.
#  2. Terminal (horizontal speed < 3 m/s), ONE engine (active_engines = 1) so the 0.32 deep-throttle floor
#     is below hover thrust: vertical descent along v_des(h) = -min(sqrt(2 a_brake h + 1),
#     1 + 0.3 h) with feed-forward, the same flare law as booster_asds_v1.
#  3. Below 800 m on steep terrain (slope > 20 deg) command divert_cmd_ms to pick a flatter spot.
#  4. On microgravity bodies (g0 < 0.05) arm anchor_grapple below 40 m.
import math

BRAKE_FRAC = 0.6
TOUCHDOWN_MS = 1.0


def step(telem, mem):
    alt = telem["alt_m"]
    vr = telem["v_radial_ms"]
    vh = telem["v_rel_tangential_ms"]
    r = telem["r_m"]
    vt = telem["v_tangential_ms"]
    g = telem["local_g_ms2"]
    m = telem["mass_t"] * 1000.0
    a_max = telem["max_thrust_kn"] * 1000.0 / m
    cmd = {"throttle": 0.0, "pitch_deg": 90.0}
    if telem["stage_fuel_t"] <= 0.0 or a_max <= 0.0:
        return cmd
    g_net = g - vt * vt / r
    if telem.get("body_g_ms2", g) < 0.05 and alt < 40.0:
        cmd["anchor_grapple"] = True
    if alt < 800.0 and telem.get("terrain_slope_deg", 0.0) > 20.0:
        cmd["divert_cmd_ms"] = 8.0

    if abs(vh) > 3.0 and not mem.get("terminal", False):
        t_go = max(5.0, abs(vh) / a_max)
        vr_des = clamp(-alt / t_go, -60.0, 0.0)
        a_v = clamp(g_net + (vr_des - vr) / 4.0, 0.0, 0.95 * a_max)
        a_h = sqrt(max(0.0, a_max * a_max - a_v * a_v))
        sign = -1.0 if vh > 0.0 else 1.0
        cmd["pitch_deg"] = degrees(atan2(a_v, sign * a_h))
        cmd["throttle"] = 1.0
        return cmd

    mem["terminal"] = True
    # one engine for the terminal phase so the 0.32 throttle floor stays below hover thrust
    a_max = telem["single_engine_thrust_kn"] * 1000.0 / m
    cmd["active_engines"] = 1
    h = max(alt, 0.0)
    a_brake = max(0.3, BRAKE_FRAC * (a_max - g))
    v_sqrt = sqrt(2.0 * a_brake * h + TOUCHDOWN_MS * TOUCHDOWN_MS)
    v_lin = TOUCHDOWN_MS + 0.3 * h
    if v_lin < v_sqrt:
        v_des = -v_lin
        ff = max(0.0, -0.3 * vr)
    else:
        v_des = -v_sqrt
        ff = max(0.0, a_brake * vr / v_des)
    a_cmd = g_net + ff + (v_des - vr) / 1.0
    pitch = 90.0 + clamp(vh * 5.0, -15.0, 15.0)
    if a_cmd < 0.30 * a_max and alt > 150.0:
        return {"throttle": 0.0, "pitch_deg": pitch, "active_engines": 1}
    cmd["throttle"] = clamp(a_cmd / a_max, 0.32, 1.0)
    cmd["pitch_deg"] = pitch
    return cmd

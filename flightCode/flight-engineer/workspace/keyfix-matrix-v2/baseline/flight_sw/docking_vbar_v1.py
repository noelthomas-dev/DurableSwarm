# docking_vbar_v1: V-bar approach and hard capture (phase orbital_docking).
#
# Hill frame, Clohessy-Wiltshire (docs_physics s4.3):
#     x'' = 3 n^2 x + 2 n y' + a_x,   y'' = -2 n x' + a_y,   |a| <= 0.45 m/s^2 (Isp_rcs 290 s)
# Return keys: thrust_x, thrust_y in -1..1 (scaled by max_rcs_accel_ms2).
# Capture within 900 s: range <= 2.2 m, speed <= 0.45 m/s, cone_angle_deg = atan2(|x|, -y) <= 18 deg.
#
# Logic: we approach from -Y along the V-bar.
#  1. Cancel the CW coupling terms explicitly (feed-forward -3 n^2 x - 2 n y' and +2 n x').
#  2. Cross-track: PD on x to keep x -> 0 (stay inside the 18 deg cone).
#  3. Along-track: track a closing-speed profile vy_des = clamp(0.004 |y|, 0.15, 1.2) m/s; final 15 m at
#     0.15-0.25 m/s, well under the 0.45 m/s capture limit.
import math

KX = 0.02
KDX = 0.35
KV = 0.4


def step(telem, mem):
    x = telem["rel_x_m"]
    y = telem["rel_y_m"]
    vx = telem["rel_vx_ms"]
    vy = telem["rel_vy_ms"]
    n = telem["mean_motion_rad_s"]
    amax = telem["max_rcs_accel_ms2"]
    if amax <= 0.0:
        return {"thrust_x": 0.0, "thrust_y": 0.0}
    ax = -3.0 * n * n * x - 2.0 * n * vy - KX * x - KDX * vx
    dist = abs(y)
    vy_des = clamp(0.004 * dist, 0.15, 1.2) if y < 0.0 else -0.15
    if dist < 15.0:
        vy_des = clamp(0.012 * dist + 0.1, 0.1, 0.25)
    ay = 2.0 * n * vx + KV * (vy_des - vy)
    return {"thrust_x": clamp(ax / amax, -1.0, 1.0), "thrust_y": clamp(ay / amax, -1.0, 1.0)}

# booster_lifter32 (tuned by playbook/lifter_tune.py): Starter Lifter Mk-I Stage 1 recovery (phase booster_landing).
#
# Runs after SECO when Stage 1 is reusable and separated with > 0.1 t fuel (docs_physics s4.3).
# Lands on the drone ship: any touchdown with downrange_m in [20 km, 680 km] at <= 3.5 m/s counts as ASDS,
# so no boostback burn is needed (ascent_v1 stages early if the impact point would pass 540 km).
# Limits: Q <= 72 kPa, load <= 14.5 g.
#
# Explicit retrograde: an omitted pitch_deg holds +90 deg (radial up), NOT retrograde. We compute the
# surface-relative retrograde direction ourselves:
#     pitch = degrees(atan2(-v_radial, -v_rel_tangential))   (+/-180 = horizontal retrograde)
#
# Logic:
#  1. Coast: hold retrograde attitude, engines off.
#  2. Entry burn: 3 engines while 20 km < alt < 65 km until speed < ENTRY_STOP_MS. Peak Q scales with
#     v^2, so this short burn keeps peak Q under the 72 kPa limit.
#  2b. Q guard: if Q passes Q_GUARD_PA while still rising, burn 3 engines retrograde.
#  3. Landing burn, single engine: track the braking profile v_des(h) = -sqrt(2 a_brake h + 0.8^2) with
#     a_brake = BRAKE_FRAC x (one-engine accel - g). Feed-forward g minus the documented booster drag
#     (vertical share), plus the profile's own deceleration a_brake and a 1 s velocity-error loop; divide by
#     sin(pitch) because only the vertical thrust share brakes the fall. Above 200 m the engine stays off while
#     drag alone brakes harder than the profile asks (relight assumed allowed; the docs are silent).
#  3b. Flare: near the ground v_des is capped at 0.8 + 0.3 h m/s, so the last 0.5 s step lands soft.
#  4. Below 300 m: pitch stays near vertical, tilting up to 12 deg against residual horizontal drift.
import math

ENTRY_TOP = 57533.98
ENTRY_BOTTOM = 20000.0
ENTRY_STOP_MS = 1270.47
Q_GUARD_PA = 35044.37
LAND_MAX_ALT = 12000.0
LAND_ENGINES = 1
ENTRY_ENGINES = 7
BRAKE_FRAC = 0.57
TOUCHDOWN_MS = 0.8
A_REF_M2 = 24.95          # clamp(6.5 + 0.045 * 410, 7, 28) for the starter Stage 1


def step(telem, mem):
    alt = telem["alt_m"]
    vr = telem["v_radial_ms"]
    vh = telem["v_rel_tangential_ms"]
    v = telem["v_surface_ms"]
    g = telem["local_g_ms2"]
    m = telem["mass_t"] * 1000.0
    n = telem["engine_count"]
    f1 = telem["single_engine_thrust_kn"] * 1000.0
    q = telem["dyn_pressure_pa"]

    retro = degrees(atan2(-vr, -vh)) if v > 0.5 else 90.0
    if telem["stage_fuel_t"] <= 0.0:
        return {"throttle": 0.0, "pitch_deg": retro}

    # 2. entry burn
    if vr < 0.0 and alt < ENTRY_TOP and alt > ENTRY_BOTTOM and v > ENTRY_STOP_MS and not mem.get("entry_done", False):
        return {"throttle": 1.0, "active_engines": min(ENTRY_ENGINES, n), "pitch_deg": retro}
    if alt <= ENTRY_BOTTOM or (v <= ENTRY_STOP_MS and alt < ENTRY_TOP):
        mem["entry_done"] = True

    # 2b. Q guard
    last_q = mem.get("last_q", 0.0)
    mem["last_q"] = q
    if alt > 3000.0 and vr < 0.0 and q > Q_GUARD_PA and q >= last_q:
        return {"throttle": 1.0, "active_engines": min(ENTRY_ENGINES, n), "pitch_deg": retro}

    # 3. landing burn
    if (vr < 0.0 and alt < LAND_MAX_ALT) or mem.get("landing", False):
        mem["landing"] = True
        a1 = f1 * LAND_ENGINES / m
        drag_a = q * 1.15 * A_REF_M2 / m
        a_brake = max(0.5, BRAKE_FRAC * (a1 - g))
        h = max(alt, 0.0)
        # sqrt profile high up, linear flare (v_td + 0.3 h) near the ground so the 0.5 s step lands soft
        v_sqrt = sqrt(2.0 * a_brake * h + TOUCHDOWN_MS * TOUCHDOWN_MS)
        v_lin = TOUCHDOWN_MS + 0.3 * h
        if v_lin < v_sqrt:
            v_des = -v_lin
            ff = max(0.0, -0.3 * vr)                  # d|v_des|/dt on the linear flare
        else:
            v_des = -v_sqrt
            ff = max(0.0, a_brake * vr / v_des)       # d|v_des|/dt on the sqrt profile
        # vertical accel needed: gravity - drag (vertical share) + profile deceleration + error feedback
        a_cmd = g - drag_a * abs(vr) / max(v, 1.0) + ff + (v_des - vr) / 1.0
        pitch = retro
        if alt < 300.0:
            pitch = 90.0 + clamp(vh * 4.0, -12.0, 12.0)
        vert = max(0.3, sin(radians(pitch)))
        if a_cmd < 0.30 * a1 * vert and alt > 200.0:
            return {"throttle": 0.0, "pitch_deg": retro}
        thr = clamp(a_cmd / (a1 * vert), 0.32, 1.0)
        return {"throttle": thr, "active_engines": LAND_ENGINES, "pitch_deg": pitch}

    return {"throttle": 0.0, "pitch_deg": retro}

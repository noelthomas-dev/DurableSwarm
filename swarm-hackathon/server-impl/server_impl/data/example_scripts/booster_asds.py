# Stage 1 recovery onto a downrange drone ship (ASDS, 20..680 km downrange).
# boostback (trim horizontal speed) -> coast -> entry burn (keep Q < 72 kPa)
# -> single/three-engine landing burn with explicit retrograde pitch.
# Omitted pitch_deg would hold +90 deg (radial up), so pitch is ALWAYS returned.
import math

BOOSTBACK_TARGET_MS = 1300.0   # surface-relative horizontal speed after boostback
ENTRY_START_ALT_M = 50000.0
ENTRY_END_SPEED_MS = 650.0


def retro_pitch(telem):
    return math.degrees(math.atan2(-telem["v_radial_ms"], -telem["v_rel_tangential_ms"]))


def step(telem, mem):
    alt = telem["alt_m"]
    vr = telem["v_radial_ms"]
    vh = telem["v_rel_tangential_ms"]
    v = telem["v_surface_ms"]
    g = telem["local_g_ms2"]
    m = max(telem["mass_t"], 0.001)
    phase = mem.get("phase", "boostback")

    if phase == "boostback":
        if vh > BOOSTBACK_TARGET_MS and alt > 60000.0:
            return {"throttle": 1.0, "pitch_deg": 180.0, "active_engines": 3}
        mem["phase"] = "coast"
        phase = "coast"

    if phase == "coast":
        if alt < ENTRY_START_ALT_M and vr < 0.0 and v > ENTRY_END_SPEED_MS:
            mem["phase"] = "entry"
            phase = "entry"
        elif alt < 8000.0 and vr < 0.0:
            mem["phase"] = "landing"
            phase = "landing"
        else:
            return {"throttle": 0.0, "pitch_deg": retro_pitch(telem)}

    if phase == "entry":
        if v > ENTRY_END_SPEED_MS:
            return {"throttle": 1.0, "pitch_deg": retro_pitch(telem), "active_engines": 3}
        mem["phase"] = "descend"
        phase = "descend"

    one = telem["single_engine_thrust_kn"] / m          # m/s^2 from one engine at full throttle
    h = max(alt - 1.0, 0.5)
    vdown = -vr
    # vertical deceleration needed to null the sink rate exactly at the pad
    need = (vdown * vdown) / (2.0 * h) + g
    if phase == "descend":
        # three-engine suicide burn trigger, with a safety floor at 2 km
        if need > 0.75 * 3.0 * one or (alt < 2000.0 and need > 0.6 * one):
            mem["phase"] = "landing"
            phase = "landing"
        else:
            return {"throttle": 0.0, "pitch_deg": retro_pitch(telem)}

    # landing burn
    if alt < 40.0:
        target_sink = 1.2
        need = g + (vdown - target_sink) * 0.8
    eng = 1
    if need > 0.98 * one:
        eng = 3
    thr = need / (one * eng)
    if vdown < 0.5 and alt < 40.0:
        thr = 0.32
    pitch = retro_pitch(telem)
    if v < 30.0:
        # near touchdown: mostly vertical, lean to kill residual horizontal speed
        pitch = clamp(90.0 + vh * 3.0, 60.0, 120.0)
    return {"throttle": clamp(thr, 0.32, 1.0), "pitch_deg": pitch, "active_engines": eng}

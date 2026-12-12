"""Elevation-shifted barometric atmosphere and synoptic wind shear (docs_physics §4.2).

    h_asl = max(0, alt_m) + max(0, elevation_m)
    H_eff = 1.04 * H_scale (h_asl < 12,000 m) else 0.90 * H_scale
    tau   = clamp((atm_top_m - h_asl) / 6000, 0, 1)
    rho   = rho_0 * exp(-h_asl / H_eff) * tau * atm_disp
    p_amb = p_0   * exp(-h_asl / H_eff) * tau * atm_disp
    T     = max(190, temp0_k - 0.0055 * min(h_asl, 12000))
    a     = max(180, sqrt(gamma_R * T))   (airless: 300 m/s)

p_0 for Earth is 101,325 Pa. The docs do not give p_0 for Mars/Venus; this mock
uses p_0 = rho_0 * 287.05 * temp0_k scaled to CO2 (R = 188.9) - INVENTED.
"""

from __future__ import annotations

import math

from .constants import BODIES, JET_STREAM

P0_EARTH = 101_325.0


def surface_pressure(body_id: str) -> float:
    b = BODIES.get(body_id, BODIES["earth"])
    if b["rho0"] <= 0.0:
        return 0.0
    if body_id == "earth":
        return P0_EARTH
    return b["rho0"] * 188.9 * b["temp0_k"]  # INVENTED (CO2 ideal gas)


def atmosphere(body_id: str, alt_m: float, elevation_m: float = 0.0, atm_disp: float = 1.0):
    """Return (rho kg/m^3, p_amb Pa, T K, a_sound m/s, h_asl m)."""
    b = BODIES.get(body_id, BODIES["earth"])
    h_asl = max(0.0, alt_m) + max(0.0, elevation_m)
    atm_top = b["atm_top_km"] * 1000.0
    if b["rho0"] <= 0.0 or atm_top <= 0.0:
        return 0.0, 0.0, b["temp0_k"], 300.0, h_asl
    temp = max(190.0, b["temp0_k"] - 0.0055 * min(h_asl, 12_000.0))
    a_sound = max(180.0, math.sqrt((b["gamma_r"] or 300.0) * temp))
    if h_asl >= atm_top:
        return 0.0, 0.0, temp, a_sound, h_asl
    h_eff = (1.04 if h_asl < 12_000.0 else 0.90) * b["h_scale_m"]
    tau = min(1.0, max(0.0, (atm_top - h_asl) / 6000.0))
    decay = math.exp(-h_asl / h_eff) * tau * atm_disp
    return b["rho0"] * decay, surface_pressure(body_id) * decay, temp, a_sound, h_asl


def wind_speed(body_id: str, h_asl: float, live_wind_shear_ms: float = 0.0, wind_disp: float = 0.0) -> float:
    """Jet-stream & synoptic wind (tangential, m/s) at h_asl."""
    prof = JET_STREAM.get(body_id)
    if prof is None:
        return 0.0
    peak, width, amp = prof
    atm_top = BODIES[body_id]["atm_top_km"] * 1000.0
    z = (h_asl - peak) / width
    if live_wind_shear_ms != 0.0:
        sign = -1.0 if wind_disp < -0.15 else 1.0
        upper_fade = min(1.0, max(0.0, (atm_top - h_asl) / 35_000.0))
        return sign * live_wind_shear_ms * (0.32 + 0.68 * math.exp(-0.5 * z * z)) * upper_fade * (1.0 + 0.10 * wind_disp)
    return wind_disp * amp * math.exp(-0.5 * z * z)

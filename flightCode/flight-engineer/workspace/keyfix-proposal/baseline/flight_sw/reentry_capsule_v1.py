# reentry_capsule_v1: lifting capsule entry (phase atmospheric_reentry).
#
# Return keys (docs_flight-vm s2.2): aoa_cmd_deg -30..30, bank_deg -180..180, optional throttle/active_engines.
# Physics (docs_physics s4.3): drag coefficient grows with |aoa| (C_D = 1.35 + 0.95 |aoa|/30); vertical lift
# L = D (L/D)max (aoa/30) cos(bank). Limits: load <= 14.5 g, touchdown <= 8 m/s (chutes alone land
# <= 14 t on Earth), ablator burn-through if it runs out while heat flux > 220 kW/m^2.
#
# Logic: classic bank-angle modulation.
#  1. Fly a fixed trim aoa (AOA_TRIM) so lift is available; above 40 km steer the vertical speed toward
#     VR_REF by choosing cos(bank): more lift-up when sinking faster than the reference, lift-down when
#     climbing (prevents skip-out).
#  2. If g_load passes G_SOFT, roll lift fully up (bank 0) to flatten the trajectory.
#  3. Below 40 km (subsonic regime is close): aoa 0, bank 0, let the automatic chutes do the rest.
#  4. No propellant is used (throttle 0).
import math

AOA_TRIM = 20.0
VR_REF = -120.0
G_SOFT = 6.0


def step(telem, mem):
    alt = telem["alt_m"]
    vr = telem["v_radial_ms"]
    if alt < 40000.0:
        return {"aoa_cmd_deg": 0.0, "bank_deg": 0.0, "throttle": 0.0}
    cosb = clamp(0.3 + (VR_REF - vr) / 80.0, -1.0, 1.0)
    if telem.get("g_load", 0.0) > G_SOFT:
        cosb = 1.0
    bank = degrees(acos(cosb))
    return {"aoa_cmd_deg": AOA_TRIM, "bank_deg": bank, "throttle": 0.0}

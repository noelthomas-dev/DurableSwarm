"""Fundamental constants and the planetary constants table.

Every value in this module is copied from /docs/physics section 1 and the
"Planetary Constants Table" in section 4 (docs-mirror/txt/docs_physics.txt).
Nothing here is invented except where a comment says INVENTED.
"""

from __future__ import annotations

import math

# --- Time model (docs_physics §1) -------------------------------------------
SIM_HOURS_PER_TICK = 8.64
SIM_SECONDS_PER_TICK = 31_104.0
DEFAULT_MATCH_TICKS = 10_080
EARTH_ROT_DEG_PER_TICK = 129.6
EARTH_SIDEREAL_HOURS = 23.93447

# --- Physical constants -------------------------------------------------------
AU_KM = 149_597_870.7
LIGHT_SPEED_KMS = 299_792.458
G0_MS2 = 9.80665
MU_SUN_KM3_S2 = 1.32712440018e11
MU_EARTH_KM3_S2 = 398_600.4418
MU_MOON_KM3_S2 = 4_904.8695
MU_MARS_KM3_S2 = 42_828.37
MU_JUPITER_KM3_S2 = 126_686_534.0
MU_EARTH = 3.986004418e14  # m^3/s^2
V_EQ_EARTH_MS = 465.1

# --- Flight engine -----------------------------------------------------------
RK4_DT_S = 0.5
MIN_THROTTLE = 0.32
DEFAULT_MAX_Q_PA = 52_000.0
FAIRING_JETTISONED_MAX_Q_PA = 14_000.0
ASCENT_MAX_G = 13.0
RECOVERY_MAX_G = 14.5
RECOVERY_MAX_Q_PA = 72_000.0
UNFAIRED_MAX_HEAT_WM2 = 280_000.0
BOOSTER_MAX_TOUCHDOWN_MS = 3.5
RTLS_MAX_PAD_ERROR_M = 1_500.0
ASDS_DOWNRANGE_M = (20_000.0, 680_000.0)
REENTRY_MAX_TOUCHDOWN_MS = 8.0
DESCENT_MAX_TOUCHDOWN_MS = 7.5
MAX_TERRAIN_SLOPE_DEG = 28.0
ISP_RCS_S = 290.0
DOCKING_MAX_ACCEL_MS2 = 0.45
DOCKING_TIME_LIMIT_S = 900.0
DOCKING_CAPTURE_RANGE_M = 2.2
DOCKING_CAPTURE_SPEED_MS = 0.45
DOCKING_CONE_DEG = 18.0

# Propellant table (docs_physics §3 "Propellant Chemistry").
PROPELLANTS: dict[str, dict] = {
    "kerolox": {"isp_vac_s": 342.0, "tank_mass_frac": 0.042, "lox_frac": 0.720, "fuel": "rp1", "vacuum_only": False},
    "methalox": {"isp_vac_s": 378.0, "tank_mass_frac": 0.048, "lox_frac": 0.780, "fuel": "lch4", "vacuum_only": False},
    "hydrolox": {"isp_vac_s": 455.0, "tank_mass_frac": 0.075, "lox_frac": 0.857, "fuel": "lh2", "vacuum_only": False},
    "lh2_ntp": {"isp_vac_s": 880.0, "tank_mass_frac": 0.115, "lox_frac": 0.000, "fuel": "lh2", "vacuum_only": True},
    "xenon_hall": {"isp_vac_s": 2900.0, "tank_mass_frac": 0.110, "lox_frac": 0.000, "fuel": "xenon", "vacuum_only": True},
}

# Planetary constants table (docs_physics §4). rot_vel for Earth is
# 465.1*cos(lat) and is computed per spaceport. gamma_R: 401.8 Earth,
# 250.0 Mars/Venus; airless bodies use a_sound = 300 m/s.
BODIES: dict[str, dict] = {
    "earth": dict(g0=9.80665, radius_km=6371.0, rot_vel_ms=465.1, temp0_k=288.0, rho0=1.225, h_scale_m=8400.0, atm_top_km=110.0, k_sg=1.7415e-4, parking_alt_km=220.0, min_safe_peri_km=145.0, v_circ_ms=7772.5, gamma_r=401.8, mu=3.986004418e14),
    "moon": dict(g0=1.625, radius_km=1737.4, rot_vel_ms=4.62, temp0_k=210.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=100.0, min_safe_peri_km=45.0, v_circ_ms=1634.0, gamma_r=None, mu=4.9048695e12),
    "mars": dict(g0=3.721, radius_km=3389.5, rot_vel_ms=241.2, temp0_k=215.0, rho0=0.020, h_scale_m=11100.0, atm_top_km=115.0, k_sg=1.90e-4, parking_alt_km=250.0, min_safe_peri_km=150.0, v_circ_ms=3430.0, gamma_r=250.0, mu=4.282837e13),
    "venus": dict(g0=8.870, radius_km=6051.8, rot_vel_ms=1.81, temp0_k=310.0, rho0=1.100, h_scale_m=14500.0, atm_top_km=180.0, k_sg=1.90e-4, parking_alt_km=300.0, min_safe_peri_km=215.0, v_circ_ms=7152.0, gamma_r=250.0, mu=3.24859e14),
    "mercury": dict(g0=3.700, radius_km=2439.7, rot_vel_ms=3.03, temp0_k=340.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=150.0, min_safe_peri_km=67.5, v_circ_ms=2917.0, gamma_r=None, mu=2.2032e13),
    "belt_ceres": dict(g0=0.284, radius_km=469.7, rot_vel_ms=92.6, temp0_k=130.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=50.0, min_safe_peri_km=22.5, v_circ_ms=347.0, gamma_r=None, mu=6.26325e10),
    "belt_psyche": dict(g0=0.124, radius_km=111.0, rot_vel_ms=46.2, temp0_k=130.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=25.0, min_safe_peri_km=11.25, v_circ_ms=106.0, gamma_r=None, mu=1.53e9),
    "jupiter_io": dict(g0=1.796, radius_km=1821.6, rot_vel_ms=75.3, temp0_k=110.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=100.0, min_safe_peri_km=45.0, v_circ_ms=1761.0, gamma_r=None, mu=5.959916e12),
    "jupiter_europa": dict(g0=1.315, radius_km=1560.8, rot_vel_ms=32.0, temp0_k=102.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=100.0, min_safe_peri_km=45.0, v_circ_ms=1389.0, gamma_r=None, mu=3.202739e12),
    "jupiter_ganymede": dict(g0=1.428, radius_km=2634.1, rot_vel_ms=26.8, temp0_k=110.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=120.0, min_safe_peri_km=54.0, v_circ_ms=1895.0, gamma_r=None, mu=9.887834e12),
    "jupiter_callisto": dict(g0=1.235, radius_km=2410.3, rot_vel_ms=10.5, temp0_k=108.0, rho0=0.0, h_scale_m=0.0, atm_top_km=0.0, k_sg=0.0, parking_alt_km=120.0, min_safe_peri_km=54.0, v_circ_ms=1684.0, gamma_r=None, mu=7.179289e12),
}
# NOTE: `mu` for bodies other than earth/moon/mars is not in the docs table;
# the values above are real published GM values (INVENTED for this mock in the
# sense that the docs do not state them).

# Microgravity bodies (docs §4 note): Phobos 0.0057, Deimos 0.0030, Trojans 0.018..0.024,
# NEAs 0.00005..0.00629 m/s^2.
MICROGRAVITY_G0 = {"mars_phobos": 0.0057, "mars_deimos": 0.0030}

# Wind shear jet-stream profiles: (peak_alt_m, width_m, amp_ms)
JET_STREAM = {"earth": (11_500.0, 4_200.0, 26.0), "venus": (18_000.0, 6_000.0, 38.0), "mars": (9_000.0, 4_500.0, 14.0)}

# Thermal bus limits (docs §5)
BUS_FREEZE_K = 218.0
BUS_BATTERY_DERATE_K = 238.0
BUS_NOMINAL_MAX_K = 345.0
BUS_RUNAWAY_K = 395.0
BUS_THROTTLE_MAX_K = 410.0
RUNAWAY_HEALTH_LOSS_PER_TICK = 0.28
CRYO_BOIL_K = {"lox": 90.2, "lh2": 20.3, "lch4": 111.6}
CRYO_HFG_KWH_PER_T = {"lox": 59.2, "lh2": 123.9, "lch4": 141.7}
CRYO_RELIEF_KPA = 285.0

# Retention / protocol constants (docs_protocol)
COMPANY_HISTORY_WINDOW_TICKS = 16


def deg2rad(x: float) -> float:
    return x * math.pi / 180.0

"""White-box physics pieces transcribed from docs_physics.txt (section numbers in comments).

Every equation here has a doc reference. Anything the docs do not give is marked ASSUMED.
"""
from __future__ import annotations

import math

G0 = 9.80665                       # s1
MU_EARTH = 3.986004418e14          # s1 (m^3/s^2)
MU_MOON = 4.9048695e12
MU_MARS = 4.282837e13
V_EQ_EARTH = 465.1                 # s2 v_rot coefficient

# s4 planetary constants table (g0, R_m, temp0_k, rho0, H_scale, atm_top_m, k_SG, parking_alt_m, min_safe_peri_m)
BODIES = {
    "earth": dict(g0=9.80665, R=6_371_000.0, mu=MU_EARTH, temp0=288.0, rho0=1.225, H=8400.0, atm_top=110_000.0,
                  k_sg=1.7415e-4, parking_alt=220_000.0, min_safe_peri=145_000.0, gamma_R=401.8, p0=101_325.0,
                  jet=(11500.0, 4200.0, 26.0), rot=465.1),
    "moon": dict(g0=1.625, R=1_737_400.0, mu=MU_MOON, temp0=100.0, rho0=0.0, H=0.0, atm_top=0.0, k_sg=0.0,
                 parking_alt=100_000.0, min_safe_peri=45_000.0, gamma_R=0.0, p0=0.0, jet=None, rot=4.62),
    "mars": dict(g0=3.721, R=3_389_500.0, mu=MU_MARS, temp0=215.0, rho0=0.020, H=11_100.0, atm_top=115_000.0,
                 k_sg=1.90e-4, parking_alt=250_000.0, min_safe_peri=150_000.0, gamma_R=250.0,
                 p0=610.0,  # ASSUMED: surface pressure is not in the docs table
                 jet=(9000.0, 4500.0, 14.0), rot=241.2),
}

# s3 propellant chemistry: base vac Isp, tank_mass_frac, lox_frac
PROPELLANTS = {
    "kerolox": (342.0, 0.042, 0.720), "methalox": (378.0, 0.048, 0.780), "hydrolox": (455.0, 0.075, 0.857),
    "lh2_ntp": (880.0, 0.115, 0.0), "xenon_hall": (2900.0, 0.110, 0.0),
}


def atmosphere(body: dict, alt_m: float, elevation_m: float = 0.0, atm_disp: float = 1.0):
    """s4.2 elevation-shifted barometric atmosphere -> (rho, p_amb, a_sound, h_asl)."""
    h = max(0.0, alt_m) + max(0.0, elevation_m)
    if body["atm_top"] <= 0.0 or h >= body["atm_top"]:
        return 0.0, 0.0, 300.0 if body["atm_top"] <= 0 else _a_sound(body, h), h
    h_eff = (1.04 if h < 12_000.0 else 0.90) * body["H"]
    tau = min(1.0, max(0.0, (body["atm_top"] - h) / 6000.0))
    decay = math.exp(-h / h_eff) * tau * atm_disp
    return body["rho0"] * decay, body["p0"] * decay, _a_sound(body, h), h


def _a_sound(body, h):
    temp = max(190.0, body["temp0"] - 0.0055 * min(h, 12_000.0))
    return max(180.0, math.sqrt(body["gamma_R"] * temp))


def wind(body: dict, h_asl: float, live_shear_ms: float, wind_disp: float) -> float:
    """s4.2 jet-stream / synoptic wind shear (m/s, along the tangential axis)."""
    if body["jet"] is None or body["atm_top"] <= 0:
        return 0.0
    peak, width, amp = body["jet"]
    z = (h_asl - peak) / width
    if live_shear_ms != 0.0:
        sign = -1.0 if wind_disp < -0.15 else 1.0
        upper_fade = min(1.0, max(0.0, (body["atm_top"] - h_asl) / 35_000.0))
        return sign * live_shear_ms * (0.32 + 0.68 * math.exp(-0.5 * z * z)) * upper_fade * (1.0 + 0.10 * wind_disp)
    return wind_disp * amp * math.exp(-0.5 * z * z)


def ascent_cd(mach: float, fairing_len: float, fairing_diam: float, fairing_attached: bool):
    """s4.2 ascent drag -> (C_d, A_ref)."""
    if fairing_attached and fairing_diam > 0:
        a_ref = math.pi * (max(1.0, fairing_diam) / 2.0) ** 2
        f = min(12.0, max(1.5, fairing_len / fairing_diam))
    else:
        a_ref, f = 16.0, 2.8
    cd_base = min(0.34, max(0.14, 0.34 / math.sqrt(f)))
    cd_trans = 0.28 * math.exp(-(((mach - 1.05) / 0.32) ** 2))
    cd_sup = 0.13 / math.sqrt(max(0.3, mach * mach - 0.85)) if mach > 1.25 else 0.0
    return (cd_base + cd_trans + cd_sup) * (1.0 if fairing_attached else 2.75), a_ref


def nozzle(isp_base: float, eps: float, p_amb: float):
    """s4.2 nozzle backpressure -> (Isp_vac, eta_p)."""
    eps_norm = min(1.0, max(0.0, math.log(eps / 8.0) / math.log(15.0)))
    isp_vac = isp_base * (0.91 + 0.13 * eps_norm)
    loss = min(0.72, max(0.0, (p_amb / 101_325.0) * (0.045 + 0.0072 * eps)))
    return isp_vac, max(0.20, 1.0 - loss)


def stage_dry_mass(prop: str, m_prop: float, n_eng: int, f_eng_kn: float, eps: float, reusable: bool,
                   vacuum_built: bool = False) -> float:
    """s3 physical stage dry-mass floor (chemical engines)."""
    _, tank_frac, _ = PROPELLANTS[prop]
    f_total = n_eng * f_eng_kn
    if prop == "lh2_ntp":
        m_eng = 3.2 + f_total / 95.0
    elif prop == "xenon_hall":
        m_eng = 0.8 + 0.45 * f_total
    else:
        m_eng = max(f_total / 1150.0, 0.08 * n_eng)
    m_reuse = min(4.5, 0.6 + 0.012 * m_prop) if reusable else 0.0
    return max(0.6, m_prop * tank_frac * (0.82 if vacuum_built else 1.0) + m_eng + 0.004 * (eps - 8.0) + m_reuse + 0.45)


def apsides(r: float, vr: float, vt: float, mu: float, r_body: float):
    """s4.1 vis-viva -> (apoapsis_alt_m, periapsis_alt_m, e). Apoapsis = inf when unbound."""
    energy = 0.5 * (vr * vr + vt * vt) - mu / r
    h = r * vt
    e = math.sqrt(max(0.0, 1.0 + 2.0 * energy * h * h / (mu * mu)))
    if energy >= 0:
        return math.inf, (h * h / mu) / (1.0 + e) - r_body, e
    a = -mu / (2.0 * energy)
    return a * (1.0 + e) - r_body, a * (1.0 - e) - r_body, e


def v_rot_earth(lat_deg: float, az_deg: float) -> float:
    """s2 surface tangential rotational assist (m/s)."""
    return V_EQ_EARTH * math.cos(math.radians(lat_deg)) * math.sin(math.radians(az_deg))

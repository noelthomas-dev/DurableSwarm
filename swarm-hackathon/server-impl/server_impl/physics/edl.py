"""Entry, descent and landing engines (docs_physics §4.2-4.3): booster recovery,
atmospheric reentry and powered descent. All use the same 0.5 s polar RK4 as
ascent (state r, theta, v_r, v_t in the inertial polar frame).

Booster recovery (booster_landing): C_d = 1.15, A_ref = clamp(6.5 + 0.045 *
m_prop_s1_t, 7, 28) m^2, q_dot = k_SG sqrt(rho / 2) v^3, no synoptic wind.
Limits: Q <= 72 kPa, load <= 14.5 g, touchdown v_surface <= 3.5 m/s inside RTLS
(pad_error <= 1,500 m) or ASDS (downrange 20..680 km). Omitted pitch_deg holds
+90 deg (radial up) - NOT retrograde.

Atmospheric reentry: R_n = max(0.5, 0.45 D), A_s = pi (D/2)^2, Sutton-Graves
convective + Tauber-Sutton radiative heating (v > 9.5 km/s), ablation above
140 kW/m^2, burn-through when ablator <= 0 and q > 220 kW/m^2,
C_D_belly = 1.35 + 0.95 |aoa|/30, L_vert = D (L/D)max (aoa/30) cos(bank),
load <= 14.5 g, touchdown <= 8 m/s.

Powered descent: touchdown <= 7.5 m/s (g0 >= 0.05) or clamp(0.45 v_esc, 1.2,
4.5) on microgravity bodies (anchor_grapple required below 40 m), effective
slope <= 28 deg (divert_cmd_ms 0..12 below 800 m reduces it).

INVENTED (documented in README): reentry interface altitude atm_top + 10 km;
reentry default propellant 5 % of last-stage capacity; chutes auto-deploy below
7 km and 250 m/s with C_dA sized so 14 t lands at 7 m/s at Earth sea level and opening
load capped at 3 g (reefing);
retro-thrust during reentry acts along -v_air; powered-descent initial states
(airless 15 km / 0.35 v_circ horizontal, atmospheric 8 km / 120 m/s, microgravity
1.5 km / 2 m/s); divert reduces slope by 1.5 deg per m/s; boulder strike if
boulder_hazard * (1 - divert/12) > 0.35; standalone booster_landing starts with
12 % of S1 propellant; unshielded vehicles use a 3 m reference diameter.
"""

from __future__ import annotations

import math

from .atmosphere import atmosphere
from .constants import (
    ASDS_DOWNRANGE_M, BOOSTER_MAX_TOUCHDOWN_MS, DESCENT_MAX_TOUCHDOWN_MS, G0_MS2, MAX_TERRAIN_SLOPE_DEG, MIN_THROTTLE,
    RECOVERY_MAX_G, RECOVERY_MAX_Q_PA, REENTRY_MAX_TOUCHDOWN_MS, RK4_DT_S, RTLS_MAX_PAD_ERROR_M,
)
from .flight_common import (
    ScriptFailure, ScriptRunner, base_telem, bool_cmd, engines_cmd, fmt_t, kinematics, num_cmd, throttle_cmd,
    trace_point,
)
from .propulsion import nozzle_eta

BOOSTER_TIME_LIMIT_S = 1_200.0
REENTRY_TIME_LIMIT_S = 3_600.0
DESCENT_TIME_LIMIT_S = 1_500.0
CHUTE_CDA_M2 = 2.0 * 14_000.0 * G0_MS2 / (1.225 * 7.0 * 7.0)  # ~4,574 m^2 (INVENTED sizing)
CHUTE_MAX_DECEL_MS2 = 3.0 * G0_MS2  # INVENTED reefing limit


def _rk4(r, th, vr, vt, dt, mu, R, v_rot, acc):
    def deriv(rr, vvr, vvt):
        ar, at = acc(rr, vvr, vvt)
        return vvr, vvt / rr - v_rot / R, ar - mu / (rr * rr) + vvt * vvt / rr, at - vvr * vvt / rr

    k1 = deriv(r, vr, vt)
    k2 = deriv(r + 0.5 * dt * k1[0], vr + 0.5 * dt * k1[2], vt + 0.5 * dt * k1[3])
    k3 = deriv(r + 0.5 * dt * k2[0], vr + 0.5 * dt * k2[2], vt + 0.5 * dt * k2[3])
    k4 = deriv(r + dt * k3[0], vr + dt * k3[2], vt + dt * k3[3])
    return (
        r + dt / 6.0 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0]),
        th + dt / 6.0 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1]),
        vr + dt / 6.0 * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2]),
        vt + dt / 6.0 * (k1[3] + 2 * k2[3] + 2 * k3[3] + k4[3]),
    )


def _engine(stage: dict | None, p_amb: float, thrust_disp: float):
    if not stage:
        return 0, 0.0, 0.0, 1.0
    eta = nozzle_eta(p_amb, stage["nozzle_expansion_ratio"])
    n = stage["engine_count"]
    return n, n * stage["thrust_per_engine_kn"] * 1000.0 * eta * thrust_disp, stage["isp_vac_s"] * eta, eta


# ----------------------------------------------------------------- booster

def simulate_booster(stage: dict, ctx, runner: ScriptRunner, init: dict, *, disp=(1.0, 1.0, 0.0),
                     trace_every_s: float = 2.0) -> dict:
    """Fly a separated reusable Stage 1 back with its booster_landing program."""
    atm_disp, thrust_disp, _wd = disp
    R, mu, v_rot = ctx.R, ctx.mu, ctx.v_rot
    r, th, vr, vt = init["r"], init["th"], init["vr"], init["vt"]
    t = float(init.get("t", 0.0))
    t0 = t
    fuel = float(init["fuel_t"])
    dry = float(stage["dry_mass_t"])
    a_ref = min(28.0, max(7.0, 6.5 + 0.045 * stage["propellant_mass_t"]))
    telem = base_telem("booster_landing", ctx, 0.0)
    telem.update(max_touchdown_speed_ms=BOOSTER_MAX_TOUCHDOWN_MS, nozzle_eps=stage["nozzle_expansion_ratio"],
                 max_q_limit_pa=RECOVERY_MAX_Q_PA, stage_idx=0)
    events: list[str] = []
    trace: list[dict] = []
    next_trace = t
    pitch = 90.0
    thr_applied = 0.0
    g_load = 0.0
    peak_q = 0.0
    outcome, recovered, touchdown, site = "lost", False, None, None

    while True:
        m_kg = (dry + fuel) * 1000.0
        alt = r - R
        rho, p_amb, _T, a_snd, _h = atmosphere(ctx.body_id, alt, ctx.elevation_m, atm_disp)
        v_rel_t = vt - v_rot * (r / R)
        v_air = math.hypot(vr, v_rel_t)
        q = 0.5 * rho * v_air * v_air
        peak_q = max(peak_q, q)
        heat = ctx.k_sg * math.sqrt(rho / 2.0) * v_air ** 3 if rho > 0 else 0.0
        if q > RECOVERY_MAX_Q_PA:
            outcome = "rud_max_q"
            events.append(f"{fmt_t(t)} Booster RUD: Q {q / 1000:.1f} kPa > 72 kPa")
            break
        if g_load > RECOVERY_MAX_G:
            outcome = "rud_overload"
            events.append(f"{fmt_t(t)} Booster RUD: load {g_load:.1f} g > 14.5 g")
            break
        if r <= R and t > t0:
            touchdown = math.hypot(vr, v_rel_t)
            dr = th * R
            if touchdown <= BOOSTER_MAX_TOUCHDOWN_MS and abs(dr) <= RTLS_MAX_PAD_ERROR_M:
                outcome, recovered, site = "landed_rtls", True, "rtls"
            elif touchdown <= BOOSTER_MAX_TOUCHDOWN_MS and ASDS_DOWNRANGE_M[0] <= dr <= ASDS_DOWNRANGE_M[1]:
                outcome, recovered, site = "landed_asds", True, "asds"
            elif touchdown <= BOOSTER_MAX_TOUCHDOWN_MS:
                outcome = "landed_off_target"
            else:
                outcome = "crashed"
            events.append(f"{fmt_t(t)} Booster touchdown {touchdown:.1f} m/s at {dr / 1000:.2f} km downrange: {outcome}")
            break
        if t - t0 >= BOOSTER_TIME_LIMIT_S:
            outcome = "timeout"
            events.append(f"{fmt_t(t)} Booster recovery timed out")
            break
        n, f_max, isp_eff, _eta = _engine(stage, p_amb, thrust_disp)
        kinematics(telem, ctx, r, th, vr, vt, 0.0, surface_relative_speed=True)
        fpa = math.atan2(vr, v_rel_t) if v_air > 15.0 else math.pi / 2.0
        aoa = min(math.pi, abs(math.radians(pitch) - fpa)) if v_air > 40.0 else 0.0
        telem.update(t=t, mach=v_air / a_snd, dyn_pressure_pa=q, aoa_deg=math.degrees(aoa), atm_pressure_pa=p_amb,
                     heat_flux_wm2=heat, convective_heat_wm2=heat, g_load=g_load, mass_t=m_kg / 1000.0, stage_fuel_t=fuel,
                     engine_count=n, single_engine_thrust_kn=stage["thrust_per_engine_kn"] * _eta * thrust_disp,
                     max_thrust_kn=f_max / 1000.0, isp_eff_s=isp_eff)
        if t >= next_trace:
            trace.append(trace_point(telem, thr_applied, pitch))
            next_trace += trace_every_s
        try:
            cmd = runner.step(dict(telem))
            thr = throttle_cmd(cmd)
            pitch = num_cmd(cmd, "pitch_deg", -180.0, 180.0, 90.0)
            active = engines_cmd(cmd, n)
        except ScriptFailure as exc:
            outcome = exc.outcome
            events.append(f"{fmt_t(t)} Booster {exc.outcome}: {exc.message}" + (f" (line {exc.line})" if exc.line else ""))
            break
        f_n = 0.0
        mdot = 0.0
        if thr > 0.0 and fuel > 1e-9:
            f_n = f_max * max(MIN_THROTTLE, min(1.0, thr)) * (active / n)
            mdot = f_n / (isp_eff * G0_MS2)
            if mdot * RK4_DT_S / 1000.0 > fuel:
                frac = fuel / (mdot * RK4_DT_S / 1000.0)
                f_n *= frac
                mdot *= frac
        thr_applied = f_n / f_max if f_max > 0 else 0.0
        pr = math.radians(pitch)
        atr, att = f_n * math.sin(pr) / m_kg, f_n * math.cos(pr) / m_kg

        def acc(rr, vvr, vvt):
            rho_, _p, _T_, _a, _hh = atmosphere(ctx.body_id, rr - R, ctx.elevation_m, atm_disp)
            if rho_ <= 0:
                return atr, att
            vat = vvt - v_rot * (rr / R)
            va = math.hypot(vvr, vat)
            if va < 1e-6:
                return atr, att
            d = 0.5 * rho_ * va * va * 1.15 * a_ref / m_kg
            return atr - d * vvr / va, att - d * vat / va

        r, th, vr, vt = _rk4(r, th, vr, vt, RK4_DT_S, mu, R, v_rot, acc)
        ar0, at0 = acc(r, vr, vt)
        g_load = math.hypot(ar0, at0) / G0_MS2
        fuel = max(0.0, fuel - mdot * RK4_DT_S / 1000.0)
        t += RK4_DT_S
    kinematics(telem, ctx, max(r, R), th, vr, vt, 0.0, surface_relative_speed=True)
    telem["t"] = t
    trace.append(trace_point(telem, thr_applied, pitch))
    return {
        "outcome": outcome, "recovered": recovered, "landing_site": site,
        "touchdown_ms": None if touchdown is None else round(touchdown, 3),
        "pad_error_m": round(abs(th * R), 1), "downrange_m": round(th * R, 1), "peak_q_pa": round(peak_q, 1),
        "fuel_remaining_t": round(fuel, 3), "flight_time_s": round(t - t0, 2), "events": events, "telemetry": trace,
    }


def booster_landing_initial_state(ctx) -> dict:
    """Standalone booster_landing stand: 62 km alt, 95 km downrange, v_r=+380, v_t=v_rot+1550 (docs)."""
    return dict(t=0.0, r=ctx.R + 62_000.0, th=95_000.0 / ctx.R, vr=380.0, vt=ctx.v_rot + 1550.0)


# ------------------------------------------------------------------ reentry

def simulate_reentry(bp: dict, ctx, runner: ScriptRunner, *, payload_mass_t: float, fuel_t: float,
                     entry_speed_ms: float | None, entry_fpa_deg: float | None, disp=(1.0, 1.0, 0.0),
                     trace_every_s: float = 2.0) -> dict:
    atm_disp, thrust_disp, _wd = disp
    R, mu, v_rot = ctx.R, ctx.mu, ctx.v_rot
    stage = bp["stages"][-1] if bp.get("stages") else None
    hs = bp.get("heatshield") or {}
    d_shield = float(hs.get("diameter_m", 0.0) or 0.0)
    shielded = d_shield > 0.0
    d_ref = d_shield if shielded else 3.0
    r_n = max(0.5, 0.45 * d_shield)
    a_s = math.pi * (d_ref / 2.0) ** 2
    ablator = float(hs.get("ablator_mass_t", 0.0) or 0.0) if shielded else 0.0
    ld_max = float(hs.get("lift_to_drag", 0.0) or 0.0)
    has_chutes = bool(hs.get("has_chutes", False))
    chute_max = 14.0 if ctx.body_id in ("earth", "venus") else 0.0
    dry = (stage["dry_mass_t"] if stage else 0.0) + float(bp.get("bus_mass_t", 0.0)) + 0.18 * d_shield ** 2 + payload_mass_t
    fuel = fuel_t
    v0 = entry_speed_ms if entry_speed_ms is not None else 1.03 * ctx.v_circ_ms
    fpa0 = math.radians(entry_fpa_deg if entry_fpa_deg is not None else -3.5)
    alt0 = ctx.atm_top_m + 10_000.0 if ctx.has_atm else 15_000.0
    r, th = R + alt0, 0.0
    vr, vt = v0 * math.sin(fpa0), v0 * math.cos(fpa0)
    t = 0.0
    telem = base_telem("atmospheric_reentry", ctx, 0.0)
    telem.update(max_touchdown_speed_ms=REENTRY_MAX_TOUCHDOWN_MS, chute_max_mass_t=chute_max,
                 nozzle_eps=stage["nozzle_expansion_ratio"] if stage else 0.0, stage_idx=len(bp.get("stages", [])) - 1)
    events = [f"{fmt_t(0)} Entry interface {alt0 / 1000:.0f} km, {v0:.0f} m/s, fpa {math.degrees(fpa0):.2f} deg"]
    trace: list[dict] = []
    next_trace = 0.0
    chutes = False
    g_load = peak_q = peak_g = peak_heat = peak_mach = 0.0
    aoa_cmd = bank = 0.0
    thr_applied = 0.0
    outcome = None
    touchdown = None
    diag = ""
    while True:
        m_kg = (dry + ablator + fuel) * 1000.0
        alt = r - R
        rho, p_amb, _T, a_snd, _h = atmosphere(ctx.body_id, alt, ctx.elevation_m, atm_disp)
        v_rel_t = vt - v_rot * (r / R)
        v_air = math.hypot(vr, v_rel_t)
        q = 0.5 * rho * v_air * v_air
        q_conv = ctx.k_sg * math.sqrt(rho / r_n) * v_air ** 3 if rho > 0 else 0.0
        q_rad = 0.0
        if v_air > 9_500.0 and rho > 0:
            q_rad = 1.6e4 * (rho / 0.002) ** 1.2 * ((v_air - 8_500.0) / 1_800.0) ** 5 * min(4.0, r_n)
        q_dot = q_conv + q_rad
        peak_q, peak_heat, peak_g = max(peak_q, q), max(peak_heat, q_dot), max(peak_g, g_load)
        peak_mach = max(peak_mach, v_air / a_snd)
        if g_load > RECOVERY_MAX_G:
            outcome, diag = "rud_overload", f"RUD: deceleration load {g_load:.1f} g > 14.5 g"
            break
        if ablator <= 0.0 and q_dot > 220_000.0:
            outcome, diag = "rud_burn_through", f"RUD: heatshield burn-through at {q_dot / 1000:.0f} kW/m^2"
            break
        if r <= R and t > 0:
            touchdown = math.hypot(vr, v_rel_t)
            if touchdown <= REENTRY_MAX_TOUCHDOWN_MS:
                outcome, diag = "landed", f"Touchdown at {touchdown:.1f} m/s, {th * R / 1000:.0f} km downrange"
            else:
                outcome, diag = "crashed", f"Impact at {touchdown:.1f} m/s (limit 8.0 m/s)"
            break
        if alt > alt0 + 60_000.0 and vr > 0:
            outcome, diag = "skip_out", "Vehicle skipped out of the atmosphere"
            break
        if t >= REENTRY_TIME_LIMIT_S:
            outcome, diag = "timeout", "Reentry time limit reached"
            break
        if has_chutes and not chutes and alt < 7_000.0 and v_air < 250.0 and ctx.has_atm:
            chutes = True
            events.append(f"{fmt_t(t)} Parachutes deployed at {alt / 1000:.1f} km, {v_air:.0f} m/s")
        n, f_max, isp_eff, eta = _engine(stage, p_amb, thrust_disp)
        kinematics(telem, ctx, r, th, vr, vt, 0.0, surface_relative_speed=True)
        telem.update(t=t, mach=v_air / a_snd, dyn_pressure_pa=q, aoa_deg=aoa_cmd, atm_pressure_pa=p_amb,
                     heat_flux_wm2=q_dot, convective_heat_wm2=q_conv, radiative_heat_wm2=q_rad, ablator_remaining_t=ablator,
                     g_load=g_load, mass_t=m_kg / 1000.0, stage_fuel_t=fuel, engine_count=n,
                     single_engine_thrust_kn=(stage["thrust_per_engine_kn"] * eta * thrust_disp) if stage else 0.0,
                     max_thrust_kn=f_max / 1000.0, isp_eff_s=isp_eff, chutes_deployed=chutes)
        if t >= next_trace:
            trace.append(trace_point(telem, thr_applied, aoa_cmd))
            next_trace += trace_every_s
        try:
            cmd = runner.step(dict(telem))
            aoa_cmd = num_cmd(cmd, "aoa_cmd_deg", -30.0, 30.0, 0.0)
            bank = num_cmd(cmd, "bank_deg", -180.0, 180.0, 0.0)
            thr = throttle_cmd(cmd)
            active = engines_cmd(cmd, n) if n else 0
        except ScriptFailure as exc:
            outcome, diag = exc.outcome, f"{exc.message}" + (f" (line {exc.line})" if exc.line else "")
            break
        f_n = mdot = 0.0
        if thr > 0 and fuel > 1e-9 and n:
            f_n = f_max * max(MIN_THROTTLE, min(1.0, thr)) * (active / n)
            mdot = f_n / (isp_eff * G0_MS2)
            if mdot * RK4_DT_S / 1000.0 > fuel:
                frac = fuel / (mdot * RK4_DT_S / 1000.0)
                f_n *= frac
                mdot *= frac
        thr_applied = f_n / f_max if f_max else 0.0
        cd = 1.35 + 0.95 * (abs(aoa_cmd) / 30.0)
        lift_frac = ld_max * (aoa_cmd / 30.0) * math.cos(math.radians(bank))
        chute_cda = CHUTE_CDA_M2 if chutes else 0.0

        def acc(rr, vvr, vvt):
            rho_, _p, _T_, _a, _hh = atmosphere(ctx.body_id, rr - R, ctx.elevation_m, atm_disp)
            vat = vvt - v_rot * (rr / R)
            va = math.hypot(vvr, vat)
            if va < 1e-6:
                return 0.0, 0.0
            ux, uy = vvr / va, vat / va
            d = 0.5 * rho_ * va * va * cd * a_s / m_kg if rho_ > 0 else 0.0
            if chute_cda and rho_ > 0:
                # reefed main chutes: opening load limited to 3 g (INVENTED)
                d += min(CHUTE_MAX_DECEL_MS2, 0.5 * rho_ * va * va * chute_cda / m_kg)
            lift = 0.5 * rho_ * va * va * cd * a_s / m_kg * lift_frac if rho_ > 0 else 0.0
            ft = f_n / m_kg
            return -(d + ft) * ux + lift, -(d + ft) * uy

        r, th, vr, vt = _rk4(r, th, vr, vt, RK4_DT_S, mu, R, v_rot, acc)
        ar0, at0 = acc(r, vr, vt)
        g_load = math.hypot(ar0, at0) / G0_MS2
        if q_dot > 140_000.0 and ablator > 0:
            ablator = max(0.0, ablator - ((q_dot - 140_000.0) * a_s) / 1.8e7 * RK4_DT_S / 1000.0)
        fuel = max(0.0, fuel - mdot * RK4_DT_S / 1000.0)
        t += RK4_DT_S
    events.append(f"{fmt_t(t)} {diag}")
    kinematics(telem, ctx, max(r, R), th, vr, vt, 0.0, surface_relative_speed=True)
    telem["t"] = t
    trace.append(trace_point(telem, thr_applied, aoa_cmd))
    return {
        "outcome": outcome, "success": outcome == "landed", "diagnostic": diag, "flight_time_s": round(t, 2),
        "peak_q_pa": round(peak_q, 1), "peak_mach": round(peak_mach, 3), "peak_g_load": round(peak_g, 3),
        "peak_heat_wm2": round(peak_heat, 1), "touchdown_ms": None if touchdown is None else round(touchdown, 3),
        "ablator_remaining_t": round(ablator, 4), "propellant_remaining_t": round(fuel, 3),
        "propellant_used_t": round(fuel_t - fuel, 3), "downrange_m": round(th * R, 1), "events": events, "telemetry": trace,
    }


# ---------------------------------------------------------- powered descent

def descent_initial_state(ctx) -> dict:
    if ctx.microgravity:
        alt, v_h, v_r = 1_500.0, 2.0, -1.0
    elif ctx.has_atm:
        alt, v_h, v_r = 8_000.0, 120.0, -180.0
    else:
        alt, v_h, v_r = 15_000.0, 0.35 * ctx.v_circ_ms, -15.0
    r = ctx.R + alt
    return dict(r=r, th=0.0, vr=v_r, vt=ctx.v_rot * (r / ctx.R) + v_h)


def simulate_powered_descent(bp: dict, ctx, runner: ScriptRunner, *, payload_mass_t: float, fuel_t: float,
                             terrain: dict | None, disp=(1.0, 1.0, 0.0), trace_every_s: float = 2.0) -> dict:
    atm_disp, thrust_disp, _wd = disp
    R, mu, v_rot = ctx.R, ctx.mu, ctx.v_rot
    stage = bp["stages"][-1] if bp.get("stages") else None
    dry = (stage["dry_mass_t"] if stage else 0.0) + float(bp.get("bus_mass_t", 0.0)) + payload_mass_t
    fuel = fuel_t
    terrain = terrain or {}
    slope = float(terrain.get("terrain_slope_deg", 4.0))
    boulders = float(terrain.get("boulder_hazard", 0.05))
    v_esc_surf = math.sqrt(2.0 * mu / R)
    td_limit = DESCENT_MAX_TOUCHDOWN_MS if not ctx.microgravity else min(4.5, max(1.2, 0.45 * v_esc_surf))
    init = descent_initial_state(ctx)
    r, th, vr, vt = init["r"], init["th"], init["vr"], init["vt"]
    t = 0.0
    telem = base_telem("powered_descent", ctx, 0.0)
    telem.update(max_touchdown_speed_ms=td_limit, terrain_slope_deg=slope, boulder_hazard=boulders,
                 anchor_required_above_ms=td_limit if ctx.microgravity else 0.0,
                 nozzle_eps=stage["nozzle_expansion_ratio"] if stage else 0.0, stage_idx=len(bp.get("stages", [])) - 1)
    events = [f"{fmt_t(0)} Powered descent initiated at {(r - R) / 1000:.1f} km"]
    trace: list[dict] = []
    next_trace = 0.0
    pitch = 90.0
    anchor = False
    divert_max = 0.0
    g_load = peak_g = peak_q = 0.0
    thr_applied = 0.0
    outcome, diag, touchdown = None, "", None
    while True:
        m_kg = (dry + fuel) * 1000.0
        alt = r - R
        rho, p_amb, _T, a_snd, _h = atmosphere(ctx.body_id, alt, ctx.elevation_m, atm_disp)
        v_rel_t = vt - v_rot * (r / R)
        v_s = math.hypot(vr, v_rel_t)
        q = 0.5 * rho * v_s * v_s
        peak_q, peak_g = max(peak_q, q), max(peak_g, g_load)
        if g_load > RECOVERY_MAX_G:
            outcome, diag = "rud_overload", f"RUD: load {g_load:.1f} g > 14.5 g"
            break
        if r <= R and t > 0:
            touchdown = v_s
            eff_slope = max(0.0, slope - 1.5 * divert_max)
            if touchdown > td_limit:
                outcome, diag = "crashed", f"Touchdown {touchdown:.2f} m/s exceeds {td_limit:.2f} m/s"
            elif ctx.microgravity and not anchor:
                outcome, diag = "bounced_no_anchor", "Microgravity touchdown without anchor_grapple armed below 40 m"
            elif eff_slope > MAX_TERRAIN_SLOPE_DEG:
                outcome, diag = "tipped_over", f"Effective terrain slope {eff_slope:.1f} deg > 28 deg"
            elif boulders * (1.0 - divert_max / 12.0) > 0.35:
                outcome, diag = "boulder_strike", f"Boulder strike (hazard {boulders:.2f})"
            else:
                outcome, diag = "landed", f"Touchdown {touchdown:.2f} m/s, slope {eff_slope:.1f} deg"
            break
        if t >= DESCENT_TIME_LIMIT_S:
            outcome, diag = "timeout", "Powered descent time limit reached"
            break
        n, f_max, isp_eff, eta = _engine(stage, p_amb, thrust_disp)
        kinematics(telem, ctx, r, th, vr, vt, 0.0, surface_relative_speed=True)
        telem.update(t=t, mach=v_s / a_snd, dyn_pressure_pa=q, atm_pressure_pa=p_amb, g_load=g_load,
                     mass_t=m_kg / 1000.0, stage_fuel_t=fuel, engine_count=n,
                     single_engine_thrust_kn=(stage["thrust_per_engine_kn"] * eta * thrust_disp) if stage else 0.0,
                     max_thrust_kn=f_max / 1000.0, isp_eff_s=isp_eff, anchor_grapple_armed=anchor,
                     terrain_slope_deg=max(0.0, slope - 1.5 * divert_max))
        if t >= next_trace:
            trace.append(trace_point(telem, thr_applied, pitch))
            next_trace += trace_every_s
        try:
            cmd = runner.step(dict(telem))
            thr = throttle_cmd(cmd)
            pitch = num_cmd(cmd, "pitch_deg", -180.0, 180.0, 90.0)
            active = engines_cmd(cmd, n) if n else 0
            divert = num_cmd(cmd, "divert_cmd_ms", 0.0, 12.0, 0.0)
            if bool_cmd(cmd, "anchor_grapple"):
                anchor = True
        except ScriptFailure as exc:
            outcome, diag = exc.outcome, exc.message + (f" (line {exc.line})" if exc.line else "")
            break
        if alt < 800.0 and divert > divert_max:
            # divert burn costs propellant for the extra lateral delta-v
            if stage and fuel > 0:
                dm = m_kg * (1.0 - math.exp(-(divert - divert_max) / (stage["isp_vac_s"] * G0_MS2))) / 1000.0
                fuel = max(0.0, fuel - dm)
            divert_max = divert
        f_n = mdot = 0.0
        if thr > 0 and fuel > 1e-9 and n:
            if stage.get("vacuum_only_engine") and p_amb > 1_000.0:
                outcome, diag = "rud_engine_atmospheric_block", "RUD: vacuum-only engine ignited in atmosphere"
                break
            f_n = f_max * max(MIN_THROTTLE, min(1.0, thr)) * (active / n)
            mdot = f_n / (isp_eff * G0_MS2)
            if mdot * RK4_DT_S / 1000.0 > fuel:
                frac = fuel / (mdot * RK4_DT_S / 1000.0)
                f_n *= frac
                mdot *= frac
        thr_applied = f_n / f_max if f_max else 0.0
        pr = math.radians(pitch)
        atr, att = f_n * math.sin(pr) / m_kg, f_n * math.cos(pr) / m_kg

        def acc(rr, vvr, vvt):
            rho_, _p, _T_, _a, _hh = atmosphere(ctx.body_id, rr - R, ctx.elevation_m, atm_disp)
            if rho_ <= 0:
                return atr, att
            vat = vvt - v_rot * (rr / R)
            va = math.hypot(vvr, vat)
            if va < 1e-6:
                return atr, att
            d = 0.5 * rho_ * va * va * 1.15 * 20.0 / m_kg  # INVENTED lander C_dA 23 m^2
            return atr - d * vvr / va, att - d * vat / va

        r, th, vr, vt = _rk4(r, th, vr, vt, RK4_DT_S, mu, R, v_rot, acc)
        ar0, at0 = acc(r, vr, vt)
        g_load = math.hypot(ar0, at0) / G0_MS2
        fuel = max(0.0, fuel - mdot * RK4_DT_S / 1000.0)
        t += RK4_DT_S
    events.append(f"{fmt_t(t)} {diag}")
    kinematics(telem, ctx, max(r, R), th, vr, vt, 0.0, surface_relative_speed=True)
    telem["t"] = t
    trace.append(trace_point(telem, thr_applied, pitch))
    return {
        "outcome": outcome, "success": outcome == "landed", "diagnostic": diag, "flight_time_s": round(t, 2),
        "peak_q_pa": round(peak_q, 1), "peak_g_load": round(peak_g, 3),
        "touchdown_ms": None if touchdown is None else round(touchdown, 3), "propellant_remaining_t": round(fuel, 3),
        "propellant_used_t": round(fuel_t - fuel, 3), "downrange_m": round(th * R, 1), "events": events, "telemetry": trace,
    }

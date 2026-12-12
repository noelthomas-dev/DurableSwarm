"""0.5 s polar 2D RK4 ascent engine (docs_physics §4.1-4.3).

State (r, theta, v_r, v_t); pad initial state (R_body, 0, 0, v_rot):

    dr/dt     = v_r
    dtheta/dt = v_t / r - v_rot / R_body
    dv_r/dt   = (F_r + D_r) / m - mu / r^2 + v_t^2 / r
    dv_t/dt   = (F_t + D_t) / m - (v_r * v_t) / r
    F_r = F sin(pitch), F_t = F cos(pitch)

Each 0.5 s step: build raw telem -> run step(telem, mem) in the VM -> apply
stage_sep / fairing_jettison -> SECO success check -> thrust (nozzle
backpressure, deep-throttle floor 0.32, active_engines) -> RK4 -> limits.

RUD rules: Q > max_q_limit (fairing max_q_pa, 14 kPa after an in-atmosphere
fairing jettison), Q > 5 kPa and Q*sin(aoa) > 0.30*max_q_limit, unfaired heating
> 280 kW/m^2, axial load > 13 g, ignition of vacuum-only propulsion at
p_amb > 1,000 Pa, ground impact after liftoff.

Orbit success: periapsis >= min_safe_peri (Earth 145 km), e < 0.22,
apoapsis < 4 * target_alt and the script commands throttle < 0.01. No auto
staging, no auto SECO.

INVENTED: 2,400 s ascent time limit; 60 s on-pad hold limit before
`no_liftoff`; g_load = |thrust + aero| / m / g0; vehicles without a fairing use
the "unfaired" 2.75x drag multiplier.
"""

from __future__ import annotations

import math

from .atmosphere import atmosphere, wind_speed
from .constants import ASCENT_MAX_G, DEFAULT_MAX_Q_PA, FAIRING_JETTISONED_MAX_Q_PA, G0_MS2, MIN_THROTTLE, RK4_DT_S, UNFAIRED_MAX_HEAT_WM2
from .flight_common import (
    ScriptFailure, ScriptRunner, apsides, base_telem, bool_cmd, engines_cmd, fmt_t, kinematics, num_cmd,
    throttle_cmd, trace_point,
)
from .propulsion import nozzle_eta

ASCENT_TIME_LIMIT_S = 2_400.0
PAD_HOLD_LIMIT_S = 60.0


def drag_coeff(mach: float, f: float, fairing_attached: bool) -> float:
    cd_base = min(0.34, max(0.14, 0.34 / math.sqrt(f)))
    cd_trans = 0.28 * math.exp(-(((mach - 1.05) / 0.32) ** 2))
    cd_sup = 0.13 / math.sqrt(max(0.3, mach * mach - 0.85)) if mach > 1.25 else 0.0
    return (cd_base + cd_trans + cd_sup) * (1.0 if fairing_attached else 2.75)


def simulate_ascent(bp: dict, ctx, runner: ScriptRunner, *, target_alt_m: float, payload_mass_t: float,
                    stage_prop: list[float], wind_shear_ms: float, disp: tuple[float, float, float],
                    booster_runner: ScriptRunner | None, trace_every_s: float) -> dict:
    atm_disp, thrust_disp, wind_disp = disp
    stages = bp["stages"]
    fairing = bp.get("fairing")
    fairing_attached = bool(fairing)
    max_q = float(fairing.get("max_q_pa", DEFAULT_MAX_Q_PA)) if fairing else DEFAULT_MAX_Q_PA
    d_ref = float(fairing["diameter_m"]) if fairing else 0.0
    if fairing:
        a_ref = math.pi * (max(1.0, d_ref) / 2.0) ** 2
        fineness = min(12.0, max(1.5, float(fairing["length_m"]) / max(d_ref, 1e-6)))
    else:
        a_ref, fineness = 16.0, 2.8
    fairing_mass = float(fairing["mass_t"]) if fairing else 0.0
    bus_mass = float(bp.get("bus_mass_t", 0.0)) + float(bp.get("heatshield_mass_t", 0.0) or 0.0)
    if bp.get("heatshield"):
        hs = bp["heatshield"]
        bus_mass += float(hs.get("ablator_mass_t", 0.0)) + 0.18 * float(hs.get("diameter_m", 0.0)) ** 2
    prop = list(stage_prop)
    prop_start = sum(prop)
    stage_idx = 0
    R, mu, v_rot = ctx.R, ctx.mu, ctx.v_rot
    target_alt = max(target_alt_m, ctx.atm_top_m + (35_000.0 if ctx.has_atm else 15_000.0))
    min_peri = ctx.min_safe_peri_m

    def stack_mass_kg() -> float:
        m = sum(stages[i]["dry_mass_t"] + prop[i] for i in range(stage_idx, len(stages)))
        m += bus_mass + payload_mass_t + (fairing_mass if fairing_attached else 0.0)
        return m * 1000.0

    r, th, vr, vt = R, 0.0, 0.0, v_rot
    t = 0.0
    lifted = False
    pitch = 90.0
    throttle_applied = 0.0
    g_load = 0.0
    dv_total = 0.0
    peak_q = peak_mach = peak_g = peak_heat = 0.0
    events: list[str] = []
    trace: list[dict] = []
    next_trace = 0.0
    booster_sep_state = None
    telem = base_telem("ascent", ctx, target_alt_m)
    telem["nozzle_eps"] = stages[0]["nozzle_expansion_ratio"] if stages else 0.0
    outcome = None
    stand_outcome = None
    diagnostic = ""
    success = False
    apo = peri = ecc = None

    def aero_at(rr, vvr, vvt):
        alt = rr - R
        rho, p_amb, _T, a_snd, h_asl = atmosphere(ctx.body_id, alt, ctx.elevation_m, atm_disp)
        vw = wind_speed(ctx.body_id, h_asl, wind_shear_ms, wind_disp) if rho > 0 else 0.0
        v_air_t = vvt - v_rot * (rr / R) - vw
        v_air = math.hypot(vvr, v_air_t)
        return rho, p_amb, a_snd, vw, v_air_t, v_air

    def finish(o, so, diag, ok=False):
        nonlocal outcome, stand_outcome, diagnostic, success
        outcome, stand_outcome, diagnostic, success = ("success" if ok else "failure"), so, diag, ok
        events.append(f"{fmt_t(t)} {diag}")

    while True:
        # ---- current environment ---------------------------------------
        rho, p_amb, a_snd, vw, v_air_t, v_air = aero_at(r, vr, vt)
        mach = v_air / a_snd if a_snd > 0 else 0.0
        q = 0.5 * rho * v_air * v_air
        fpa = math.atan2(vr, v_air_t) if v_air > 15.0 else math.pi / 2.0
        aoa = min(math.pi, abs(math.radians(pitch) - fpa)) if v_air > 40.0 else 0.0
        q_heat = ctx.k_sg * math.sqrt(rho / 1.5) * v_air ** 3 if (rho > 0 and not fairing_attached) else 0.0
        m_kg = stack_mass_kg()
        st = stages[stage_idx] if stages else None
        n_eng = st["engine_count"] if st else 0
        eta = nozzle_eta(p_amb, st["nozzle_expansion_ratio"]) if st else 1.0
        f_max_n = (n_eng * st["thrust_per_engine_kn"] * 1000.0 * eta * thrust_disp) if st else 0.0
        isp_eff = (st["isp_vac_s"] * eta) if st else 0.0
        peak_q = max(peak_q, q)
        peak_mach = max(peak_mach, mach)
        peak_heat = max(peak_heat, q_heat)
        peak_g = max(peak_g, g_load)

        # ---- limits ------------------------------------------------------
        if lifted:
            if q > max_q:
                finish("failure", "rud_max_q", f"RUD: dynamic pressure {q / 1000:.1f} kPa exceeded max-Q limit {max_q / 1000:.1f} kPa")
                break
            if q > 5_000.0 and q * math.sin(aoa) > 0.30 * max_q:
                finish("failure", "rud_aero_aoa", f"RUD: aerodynamic breakup, Q*sin(aoa)={q * math.sin(aoa) / 1000:.1f} kPa at aoa {math.degrees(aoa):.1f} deg")
                break
            if q_heat > UNFAIRED_MAX_HEAT_WM2:
                finish("failure", "rud_heating", f"RUD: unfaired heating {q_heat / 1000:.0f} kW/m^2 > 280 kW/m^2")
                break
            if g_load > ASCENT_MAX_G:
                finish("failure", "rud_overload", f"RUD: axial load {g_load:.1f} g > 13.0 g")
                break
            if r < R:
                finish("failure", "crashed", f"Ground impact at {abs(th * R) / 1000:.1f} km downrange ({math.hypot(vr, vt - v_rot):.0f} m/s)")
                break
        if t >= ASCENT_TIME_LIMIT_S:
            a_, p_, e_, _ = apsides(r, vr, vt, mu, R)
            finish("failure", "timeout", f"Flight time limit reached without SECO in a valid orbit (apo {a_ / 1000:.0f} km, peri {p_ / 1000:.0f} km)")
            break
        if not lifted and t >= PAD_HOLD_LIMIT_S:
            finish("failure", "no_liftoff", "Vehicle never lifted off the pad (insufficient thrust or zero throttle)")
            break

        # ---- telem + script -------------------------------------------------
        kinematics(telem, ctx, r, th, vr, vt, vw)
        telem.update(
            t=t, mach=mach, dyn_pressure_pa=q, max_q_limit_pa=max_q, aoa_deg=math.degrees(aoa), atm_pressure_pa=p_amb,
            heat_flux_wm2=q_heat, convective_heat_wm2=q_heat, radiative_heat_wm2=0.0, g_load=g_load,
            mass_t=m_kg / 1000.0, stage_idx=stage_idx, stage_fuel_t=prop[stage_idx] if stages else 0.0,
            engine_count=n_eng, single_engine_thrust_kn=(st["thrust_per_engine_kn"] * eta * thrust_disp) if st else 0.0,
            max_thrust_kn=f_max_n / 1000.0, isp_eff_s=isp_eff, nozzle_eps=st["nozzle_expansion_ratio"] if st else 0.0,
            fairing_attached=fairing_attached,
        )
        if t >= next_trace:
            trace.append(trace_point(telem, throttle_applied, pitch))
            next_trace += trace_every_s
        try:
            cmd = runner.step(dict(telem))
            thr = throttle_cmd(cmd)
            pitch_cmd = num_cmd(cmd, "pitch_deg", -90.0, 90.0, 90.0)
            active = engines_cmd(cmd, n_eng)
            want_sep = bool_cmd(cmd, "stage_sep")
            want_jett = bool_cmd(cmd, "fairing_jettison")
        except ScriptFailure as exc:
            where = f" (line {exc.line})" if exc.line else ""
            finish("failure", exc.outcome, f"{'Flight computer VmError' if exc.outcome == 'vm_error' else 'Script error'}: {exc.message}{where}")
            break
        pitch = pitch_cmd

        # ---- discrete commands ---------------------------------------------
        if want_jett and fairing_attached:
            fairing_attached = False
            if p_amb > 0.0:
                max_q = FAIRING_JETTISONED_MAX_Q_PA
            events.append(f"{fmt_t(t)} Fairing jettison at {(r - R) / 1000:.1f} km (Q {q / 1000:.2f} kPa)")
        if want_sep:
            if stage_idx < len(stages) - 1:
                sep_fuel = prop[stage_idx]
                events.append(f"{fmt_t(t)} Stage {stage_idx + 1} separation at {(r - R) / 1000:.1f} km, {math.hypot(vr, vt):.0f} m/s ({sep_fuel:.1f} t fuel left)")
                if stage_idx == 0:
                    booster_sep_state = dict(t=t, r=r, th=th, vr=vr, vt=vt, fuel_t=sep_fuel, stage=stages[0])
                stage_idx += 1
                st = stages[stage_idx]
                n_eng = st["engine_count"]
                active = n_eng
                eta = nozzle_eta(p_amb, st["nozzle_expansion_ratio"])
                f_max_n = n_eng * st["thrust_per_engine_kn"] * 1000.0 * eta * thrust_disp
                isp_eff = st["isp_vac_s"] * eta
                m_kg = stack_mass_kg()
            else:
                pass  # last stage: nothing to separate

        # ---- SECO success check -----------------------------------------------
        if thr < 0.01 and lifted:
            apo, peri, ecc, _E = apsides(r, vr, vt, mu, R)
            if peri >= min_peri and ecc < 0.22 and apo < 4.0 * target_alt:
                finish("success", "orbit_achieved",
                       f"SECO — Stable orbit achieved! {peri / 1000:.1f} x {apo / 1000:.1f} km (Max-Q {peak_q / 1000:.1f} kPa, peak {peak_g:.1f}g, Δv {dv_total:.0f} m/s)", ok=True)
                break

        # ---- thrust -------------------------------------------------------------
        f_n = 0.0
        mdot = 0.0
        if thr > 0.0 and st is not None and prop[stage_idx] > 1e-9:
            if st.get("vacuum_only_engine") and p_amb > 1_000.0:
                finish("failure", "rud_engine_atmospheric_block", f"RUD: vacuum-only {st['propellant']} engine ignited at p_amb {p_amb:.0f} Pa > 1,000 Pa")
                break
            f_n = f_max_n * max(MIN_THROTTLE, min(1.0, thr)) * (active / n_eng)
            mdot = f_n / (isp_eff * G0_MS2)
            burn = mdot * RK4_DT_S / 1000.0
            if burn > prop[stage_idx]:
                frac = prop[stage_idx] / burn
                f_n *= frac
                mdot *= frac
        throttle_applied = (f_n / f_max_n) if f_max_n > 0 else 0.0
        pr = math.radians(pitch)
        a_thr_r = f_n * math.sin(pr) / m_kg
        a_thr_t = f_n * math.cos(pr) / m_kg

        # On-pad hold until net vertical acceleration is positive.
        if not lifted:
            if a_thr_r - mu / (R * R) + vt * vt / R <= 0.0:
                prop[stage_idx] = max(0.0, prop[stage_idx] - mdot * RK4_DT_S / 1000.0)
                t += RK4_DT_S
                g_load = (f_n / m_kg) / G0_MS2
                continue
            lifted = True
            events.append(f"{fmt_t(t)} Liftoff (azimuth {ctx.azimuth_deg:.1f} deg, TWR {f_n / (m_kg * mu / (R * R)):.2f})")


        def acc(rr, vvr, vvt):
            rho_, _p, a_, vw_, vat_, va_ = aero_at(rr, vvr, vvt)
            if rho_ <= 0.0 or va_ < 1e-6:
                return a_thr_r, a_thr_t
            mach_ = va_ / a_
            cd = drag_coeff(mach_, fineness, fairing_attached)
            dmag = 0.5 * rho_ * va_ * va_ * cd * a_ref / m_kg
            return a_thr_r - dmag * (vvr / va_), a_thr_t - dmag * (vat_ / va_)

        def deriv(rr, vvr, vvt):
            ar, at = acc(rr, vvr, vvt)
            return vvr, vvt / rr - v_rot / R, ar - mu / (rr * rr) + vvt * vvt / rr, at - vvr * vvt / rr

        dt = RK4_DT_S
        k1 = deriv(r, vr, vt)
        k2 = deriv(r + 0.5 * dt * k1[0], vr + 0.5 * dt * k1[2], vt + 0.5 * dt * k1[3])
        k3 = deriv(r + 0.5 * dt * k2[0], vr + 0.5 * dt * k2[2], vt + 0.5 * dt * k2[3])
        k4 = deriv(r + dt * k3[0], vr + dt * k3[2], vt + dt * k3[3])
        r += dt / 6.0 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
        th += dt / 6.0 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
        vr += dt / 6.0 * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2])
        vt += dt / 6.0 * (k1[3] + 2 * k2[3] + 2 * k3[3] + k4[3])
        # aero + thrust (non-gravitational) acceleration for g_load
        ar0, at0 = acc(r, vr, vt)
        g_load = math.hypot(ar0, at0) / G0_MS2
        if st is not None:
            prop[stage_idx] = max(0.0, prop[stage_idx] - mdot * dt / 1000.0)
        dv_total += (f_n / m_kg) * dt
        t += dt

    # final telemetry sample
    kinematics(telem, ctx, r, th, vr, vt, 0.0)
    telem["t"] = t
    telem["mass_t"] = stack_mass_kg() / 1000.0
    trace.append(trace_point(telem, throttle_applied, pitch))
    if apo is None or not success:
        apo, peri, ecc, _E = apsides(max(r, R), vr, vt, mu, R)
    inc = None
    if ctx.body_id == "earth":
        c = math.cos(math.radians(ctx.lat_deg)) * math.sin(math.radians(ctx.azimuth_deg))
        inc = math.degrees(math.acos(max(-1.0, min(1.0, c))))
    prop_used = prop_start - sum(prop)
    result = {
        "phase": "ascent",
        "outcome": outcome,
        "stand_outcome": stand_outcome,
        "success": success,
        "diagnostic": (f"Orbit achieved at {fmt_t(t)}: {peri / 1000:.1f} x {apo / 1000:.1f} km (Max-Q {peak_q / 1000:.1f} kPa, peak {peak_g:.1f}g, Δv {dv_total:.0f} m/s)"
                       if success else diagnostic),
        "flight_time_s": round(t, 2),
        "peak_q_pa": round(peak_q, 1),
        "peak_mach": round(peak_mach, 3),
        "peak_g_load": round(peak_g, 3),
        "peak_heat_wm2": round(peak_heat, 1),
        "achieved_apoapsis_m": None if not math.isfinite(apo) else round(apo, 1),
        "achieved_periapsis_m": round(peri, 1),
        "achieved_eccentricity": round(ecc, 5),
        "achieved_inclination_deg": None if inc is None else round(inc, 3),
        "delta_v_expended_ms": round(dv_total, 1),
        "propellant_used_t": round(prop_used, 3),
        "propellant_remaining_t": round(sum(prop[stage_idx:]), 3),
        "stage_propellant_remaining_t": [round(x, 3) for x in prop],
        "final_stage_idx": stage_idx,
        "final_mass_t": round(stack_mass_kg() / 1000.0, 3),
        "fairing_attached": fairing_attached,
        "booster_separated": booster_sep_state is not None,
        "booster_fuel_at_sep_t": None if booster_sep_state is None else round(booster_sep_state["fuel_t"], 3),
        "booster_recovered": False,
        "booster_touchdown_ms": None,
        "booster_pad_error_m": None,
        "booster_outcome": None,
        "events": events,
        "telemetry": trace,
        "booster_telemetry": [],
        "ops_used": runner.ops_total,
    }

    # ---- booster recovery ---------------------------------------------------
    if booster_sep_state is not None:
        s1 = booster_sep_state["stage"]
        if not s1.get("reusable"):
            result["booster_outcome"] = "expended"
        elif booster_runner is None:
            result["booster_outcome"] = "expended_no_program"
        elif booster_sep_state["fuel_t"] <= 0.1:
            result["booster_outcome"] = "expended_no_fuel"
            events.append(f"{fmt_t(booster_sep_state['t'])} Booster expended: <= 0.1 t fuel at separation")
        else:
            from .edl import simulate_booster

            b = simulate_booster(s1, ctx, booster_runner, booster_sep_state, disp=disp, trace_every_s=trace_every_s)
            result["booster_recovered"] = b["recovered"]
            result["booster_touchdown_ms"] = b["touchdown_ms"]
            result["booster_pad_error_m"] = b["pad_error_m"]
            result["booster_outcome"] = b["outcome"]
            result["booster_landing_site"] = b.get("landing_site")
            result["booster_telemetry"] = b["telemetry"]
            result["booster_peak_q_pa"] = b["peak_q_pa"]
            result["booster_ops_used"] = booster_runner.ops_total
            events.extend(b["events"])
    return result

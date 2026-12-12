"""Local 0.5 s polar RK4 flight twin (ascent + booster_landing + atmospheric_reentry + powered_descent
+ orbital_docking), built from docs_physics.txt s4 and docs_flight-vm.txt s2.

It runs the SAME step(telem, mem) source we upload, through sim/vm_exec.Program.

Doc-derived: equations of motion, atmosphere, wind shear, drag, nozzle backpressure, throttle floor, mass flow,
regime limits and success criteria, vis-viva, staging/booster rules, Clohessy-Wiltshire docking.

ASSUMED (docs silent; check against one HITL run and adjust):
  * stage_sep / fairing_jettison act at the start of the step that commands them; the new stage's engines
    burn in that same step.
  * omitted throttle = 0.0; 0 < throttle < 0.32 is raised to 0.32 (the s4.2 clamp); out-of-range = script_error.
  * g_load = |thrust + aero force| / (m * g0).
  * ascent time limit 2,400 s; booster 1,200 s; reentry 3,600 s; descent 1,500 s; docking 900 s (documented).
  * reentry chutes auto-deploy below 7 km and 250 m/s; chute size lands 14 t at 7 m/s at sea level.
  * powered descent: divert_cmd_ms below 800 m lowers effective slope by 1.5 deg per m/s.
  * start states for standalone reentry / descent / docking runs are our own picks (see *_default_state()).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from sim.physics import (BODIES, G0, apsides, ascent_cd, atmosphere, nozzle, wind)
from sim.vm_exec import Program, VmError

DT = 0.5

# Starter Lifter Mk-I from the quickstart (stages) + /v1/catalog blueprints[] (fairing mass, bus mass, dry masses).
STARTER_LIFTER = {
    "id": "bp_starter_lifter_mk1",
    "stages": [
        {"name": "Booster-S1", "propellant": "methalox", "propellant_mass_t": 410.0, "engine_count": 9,
         "thrust_per_engine_kn": 890.0, "nozzle_expansion_ratio": 16.0, "reusable": True, "dry_mass_t": 31.6272},
        {"name": "Upper-S2", "propellant": "hydrolox", "propellant_mass_t": 110.0, "engine_count": 2,
         "thrust_per_engine_kn": 580.0, "nozzle_expansion_ratio": 78.0, "reusable": False, "dry_mass_t": 9.9887},
    ],
    "fairing": {"diameter_m": 4.8, "length_m": 12.5, "max_q_pa": 54000.0, "mass_t": 2.073},
    "bus_mass_t": 1.4,
    "cargo_capacity_t": 13.5,
}
ISP_BASE = {"kerolox": 342.0, "methalox": 378.0, "hydrolox": 455.0, "lh2_ntp": 880.0, "xenon_hall": 2900.0}


@dataclass
class Dispersion:
    atm: float = 1.0      # [0.985, 1.015]
    thrust: float = 1.0   # [0.990, 1.010]
    wind: float = 0.0     # [-1, 1]

    @staticmethod
    def from_seed(seed: int | None) -> "Dispersion":
        if seed is None:
            return Dispersion()
        rng = random.Random(seed)
        return Dispersion(rng.uniform(0.985, 1.015), rng.uniform(0.990, 1.010), rng.uniform(-1.0, 1.0))


@dataclass
class FlightResult:
    phase: str
    outcome: str
    diagnostic: str
    t: float
    peak_q_pa: float = 0.0
    peak_g: float = 0.0
    peak_mach: float = 0.0
    peak_heat_wm2: float = 0.0
    apoapsis_m: float | None = None
    periapsis_m: float | None = None
    ecc: float | None = None
    propellant_remaining_t: float = 0.0
    max_ops_step: int = 0
    events: list = field(default_factory=list)
    trace: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)
    booster: "FlightResult | None" = None

    @property
    def ok(self) -> bool:
        return self.outcome in ("orbit_achieved", "landed", "docked")

    def summary(self) -> dict:
        d = {k: getattr(self, k) for k in ("phase", "outcome", "diagnostic", "t", "peak_q_pa", "peak_g",
                                           "peak_mach", "peak_heat_wm2", "apoapsis_m", "periapsis_m", "ecc",
                                           "propellant_remaining_t", "max_ops_step")}
        d.update(self.extra)
        if self.booster:
            d["booster"] = self.booster.summary()
        return d


class _Fail(Exception):
    def __init__(self, outcome, msg):
        super().__init__(msg)
        self.outcome = outcome


def _throttle(cmd: dict) -> float:
    thr = cmd.get("throttle", 0.0)
    if thr is None:
        thr = 0.0
    thr = float(thr)
    if math.isnan(thr) or thr < 0.0 or thr > 1.0:
        raise _Fail("script_error", f"throttle {thr} outside 0.0 | 0.32..1.0")
    return 0.0 if thr <= 0.0 else max(0.32, thr)


def _num(cmd: dict, key: str, default: float, lo: float, hi: float) -> float:
    v = cmd.get(key, default)
    if v is None:
        v = default
    v = float(v)
    if math.isnan(v) or v < lo or v > hi:
        raise _Fail("script_error", f"{key} {v} outside {lo}..{hi}")
    return v


def _rk4(state, deriv, dt=DT):
    k1 = deriv(state)
    k2 = deriv([s + 0.5 * dt * k for s, k in zip(state, k1)])
    k3 = deriv([s + 0.5 * dt * k for s, k in zip(state, k2)])
    k4 = deriv([s + dt * k for s, k in zip(state, k3)])
    return [s + dt / 6.0 * (a + 2 * b + 2 * c + d) for s, a, b, c, d in zip(state, k1, k2, k3, k4)]


# --------------------------------------------------------------------------------------------- ascent
def simulate_ascent(program: Program, vehicle: dict = STARTER_LIFTER, *, lat_deg: float = 28.57,
                    azimuth_deg: float = 45.0, elevation_m: float = 3.0, payload_t: float = 0.0,
                    live_wind_shear_ms: float = 0.0, disp: Dispersion | None = None,
                    target_alt_m: float = 400_000.0, fuel_fraction: float = 1.0,
                    booster_program: Program | None = None, record: bool = False,
                    max_time_s: float = 2400.0) -> FlightResult:
    body = BODIES["earth"]
    disp = disp or Dispersion()
    R, mu = body["R"], body["mu"]
    v_rot = 465.1 * math.cos(math.radians(lat_deg)) * math.sin(math.radians(azimuth_deg))
    stages = [dict(s) for s in vehicle["stages"]]
    for s in stages:
        s["fuel_t"] = s["propellant_mass_t"] * fuel_fraction
        s["isp_base"] = ISP_BASE[s["propellant"]]
    fairing = vehicle.get("fairing") or {}
    fairing_attached = bool(fairing)
    max_q = float(fairing.get("max_q_pa", 52_000.0)) if fairing else 52_000.0
    mass_t = sum(s["dry_mass_t"] + s["fuel_t"] for s in stages) + fairing.get("mass_t", 0.0) \
        + vehicle.get("bus_mass_t", 0.0) + payload_t
    tgt = max(target_alt_m, body["atm_top"] + 35_000.0)
    min_peri = body["atm_top"] + 35_000.0
    st = [R, 0.0, 0.0, v_rot, mass_t * 1000.0]   # r, theta, v_r, v_t (inertial), m(kg)
    idx = 0
    t = 0.0
    res = FlightResult("ascent", "timeout", "", 0.0)
    sep_state = None
    lifted = False
    last_g = 0.0

    def env(s, fair):
        r, _, vr, vt, _m = s
        alt = r - R
        rho, p, a_snd, h = atmosphere(body, alt, elevation_m, disp.atm)
        vw = wind(body, h, live_wind_shear_ms, disp.wind)
        v_air_t = vt - v_rot * (r / R) - vw
        v_air = math.hypot(vr, v_air_t)
        return alt, rho, p, a_snd, h, vw, v_air_t, v_air

    try:
        while t < max_time_s:
            r, th, vr, vt, m = st
            alt, rho, p, a_snd, h, vw, v_air_t, v_air = env(st, fairing_attached)
            mach = v_air / a_snd
            q = 0.5 * rho * v_air * v_air
            stg = stages[idx]
            isp_vac, eta = nozzle(stg["isp_base"], stg["nozzle_expansion_ratio"], p)
            f_eng = stg["thrust_per_engine_kn"] * eta * disp.thrust
            apo, peri, ecc = apsides(r, vr, vt, mu, R)
            fpa = math.atan2(vr, v_air_t) if v_air > 15.0 else math.pi / 2
            telem = {
                "phase": "ascent", "body_id": "earth", "t": t, "alt_m": alt, "r_m": r, "body_radius_m": R,
                "body_mu_m3_s2": mu, "body_g_ms2": body["g0"], "gravity_ms2": body["g0"],
                "local_g_ms2": mu / (r * r), "rot_vel_ms": v_rot, "escape_vel_ms": math.sqrt(2 * mu / r),
                "target_alt_m": tgt, "downrange_m": th * R, "pad_error_m": 0.0, "v_radial_ms": vr,
                "v_tangential_ms": vt, "v_rel_tangential_ms": vt - v_rot * (r / R),
                "v_surface_ms": math.hypot(vr, vt - v_rot * (r / R)), "v_air_ms": v_air, "wind_shear_ms": vw,
                "orbital_speed_ms": math.hypot(vr, vt), "speed_ms": math.hypot(vr, vt), "mach": mach,
                "dyn_pressure_pa": q, "max_q_limit_pa": max_q, "aoa_deg": 0.0, "atm_pressure_pa": p,
                "heat_flux_wm2": 0.0 if fairing_attached else body["k_sg"] * math.sqrt(rho / 1.5) * v_air ** 3,
                "g_load": last_g, "mass_t": m / 1000.0, "stage_idx": idx, "stage_fuel_t": stg["fuel_t"],
                "engine_count": stg["engine_count"], "single_engine_thrust_kn": f_eng, "min_throttle": 0.32,
                "max_thrust_kn": f_eng * stg["engine_count"], "isp_eff_s": isp_vac * eta,
                "nozzle_eps": stg["nozzle_expansion_ratio"], "fairing_attached": fairing_attached,
            }
            cmd = program.run(telem)
            res.max_ops_step = max(res.max_ops_step, program.ops_call)
            # --- discrete events
            if cmd.get("stage_sep") and idx < len(stages) - 1:
                sep_fuel = stg["fuel_t"]
                res.events.append(f"T+{t:.1f}s stage {idx + 1} separation ({sep_fuel:.1f} t left, "
                                  f"alt {alt / 1000:.1f} km, v {math.hypot(vr, vt):.0f} m/s)")
                if idx == 0:
                    sep_state = dict(r=r, th=th, vr=vr, vt=vt, fuel_t=sep_fuel, stage=dict(stg), t=t)
                m -= (stg["dry_mass_t"] + stg["fuel_t"]) * 1000.0
                idx += 1
                stg = stages[idx]
                st[4] = m
                isp_vac, eta = nozzle(stg["isp_base"], stg["nozzle_expansion_ratio"], p)
                f_eng = stg["thrust_per_engine_kn"] * eta * disp.thrust
            if cmd.get("fairing_jettison") and fairing_attached:
                fairing_attached = False
                m -= fairing.get("mass_t", 0.0) * 1000.0
                st[4] = m
                if h < body["atm_top"]:
                    max_q = 14_000.0
                res.events.append(f"T+{t:.1f}s fairing jettison at {alt / 1000:.1f} km (Q {q:.0f} Pa)")
            thr = _throttle(cmd)
            pitch = _num(cmd, "pitch_deg", 90.0, -90.0, 90.0)
            n_act = int(_num(cmd, "active_engines", stg["engine_count"], 1, stg["engine_count"]))
            # --- explicit SECO check (docs s4.3)
            if thr < 0.01 and peri >= min_peri and ecc < 0.22 and apo < 4 * tgt:
                res.outcome = "orbit_achieved"
                res.diagnostic = (f"Orbit achieved at T+{t:.1f}s: {peri / 1000:.1f} x {apo / 1000:.1f} km "
                                  f"(Max-Q {res.peak_q_pa / 1000:.1f} kPa, peak {res.peak_g:.1f}g)")
                res.events.append(f"T+{t:.1f}s SECO")
                break
            f_n = f_eng * 1000.0 * thr * n_act if (thr > 0 and stg["fuel_t"] > 0) else 0.0
            mdot = f_n / (isp_vac * eta * G0) if f_n > 0 else 0.0
            frac = 1.0
            if mdot > 0 and mdot * DT > stg["fuel_t"] * 1000.0:
                frac = stg["fuel_t"] * 1000.0 / (mdot * DT)
                f_n *= frac
                mdot *= frac
            pr = math.radians(pitch)
            cd, a_ref = ascent_cd(mach, fairing.get("length_m", 0.0), fairing.get("diameter_m", 0.0),
                                  fairing_attached)

            def deriv(s):
                rr, _th, vvr, vvt, mm = s
                al, rh, _p, _a, hh, _vw, vat, va = env(s, fairing_attached)
                drag = 0.5 * rh * va * va * cd * a_ref
                dr_ = -drag * vvr / va if va > 1e-6 else 0.0
                dt_ = -drag * vat / va if va > 1e-6 else 0.0
                ar = (f_n * math.sin(pr) + dr_) / mm - mu / (rr * rr) + vvt * vvt / rr
                at = (f_n * math.cos(pr) + dt_) / mm - vvr * vvt / rr
                return [vvr, vvt / rr - v_rot / R, ar, at, -mdot]

            new = _rk4(st, deriv)
            # hold-down on the pad until thrust lifts the vehicle
            if not lifted:
                if new[0] <= R:
                    new = [R, 0.0, 0.0, v_rot, new[4]]
                else:
                    lifted = True
            stg["fuel_t"] = max(0.0, stg["fuel_t"] - mdot * DT / 1000.0)
            st = new
            t += DT
            # --- limits at the new state with the applied command
            alt, rho, p, a_snd, h, vw, v_air_t, v_air = env(st, fairing_attached)
            q = 0.5 * rho * v_air * v_air
            fpa = math.atan2(st[2], v_air_t) if v_air > 15.0 else math.pi / 2
            aoa = min(math.pi, abs(pr - fpa)) if v_air > 40.0 else 0.0
            drag = 0.5 * rho * v_air * v_air * cd * a_ref
            fx = f_n * math.cos(pr) - (drag * v_air_t / v_air if v_air > 1e-6 else 0.0)
            fy = f_n * math.sin(pr) - (drag * st[2] / v_air if v_air > 1e-6 else 0.0)
            last_g = math.hypot(fx, fy) / (st[4] * G0)
            heat = 0.0 if fairing_attached else body["k_sg"] * math.sqrt(rho / 1.5) * v_air ** 3
            res.peak_q_pa = max(res.peak_q_pa, q)
            res.peak_g = max(res.peak_g, last_g)
            res.peak_mach = max(res.peak_mach, v_air / a_snd)
            res.peak_heat_wm2 = max(res.peak_heat_wm2, heat)
            if record and int(t * 2) % 10 == 0:
                apo, peri, ecc = apsides(st[0], st[2], st[3], mu, R)
                res.trace.append(dict(t=t, alt=alt, vr=st[2], vt=st[3], q=q, g=last_g, pitch=pitch, thr=thr,
                                      stage=idx, fuel=stg["fuel_t"], apo=apo, peri=peri, aoa=math.degrees(aoa)))
            if q > max_q:
                raise _Fail("rud_max_q", f"Q {q:.0f} Pa > limit {max_q:.0f} Pa at {alt / 1000:.1f} km")
            if q > 5000.0 and q * math.sin(aoa) > 0.30 * max_q:
                raise _Fail("rud_aero_load", f"Q*sin(aoa) {q * math.sin(aoa):.0f} Pa (aoa {math.degrees(aoa):.1f})")
            if heat > 280_000.0:
                raise _Fail("rud_heating", f"unfaired heating {heat:.0f} W/m^2")
            if last_g > 13.0:
                raise _Fail("rud_g_load", f"axial load {last_g:.1f} g > 13 g")
            if lifted and alt < 0.0:
                raise _Fail("crash", f"impact at T+{t:.1f}s, {st[1] * R / 1000:.1f} km downrange")
        else:
            res.diagnostic = f"no valid SECO within {max_time_s:.0f} s"
    except _Fail as f:
        res.outcome, res.diagnostic = f.outcome, str(f)
    except VmError as e:
        res.outcome, res.diagnostic = "vm_error", str(e)
    res.t = t
    r, _, vr, vt, m = st
    res.apoapsis_m, res.periapsis_m, res.ecc = apsides(r, vr, vt, mu, R)
    res.propellant_remaining_t = sum(s["fuel_t"] for s in stages[idx:])
    res.extra["stage_idx_final"] = idx
    if res.outcome == "orbit_achieved":
        # s2: upper stage pays the plane change into the shell inclination (computed by caller if needed)
        res.extra["upper_fuel_t"] = stages[idx]["fuel_t"]
        res.extra["final_mass_t"] = m / 1000.0
    if sep_state and booster_program is not None and vehicle["stages"][0].get("reusable") \
            and sep_state["fuel_t"] > 0.1:
        res.booster = simulate_booster(booster_program, sep_state, v_rot=v_rot, elevation_m=elevation_m,
                                       disp=disp, record=record)
    elif sep_state is None:
        res.extra["booster_note"] = "no stage separation"
    return res


# --------------------------------------------------------------------------------------------- landing family
def _descent_loop(program, phase, body, st, *, v_rot, stage, elevation_m=0.0, disp=None, max_time_s=1200.0,
                  drag_fn=None, record=False, limits=None, touchdown_ok=None, pad_downrange_m=0.0,
                  extra_telem=None, heat_fn=None, extra_cmd=None, pitch_range=(-180.0, 180.0)):
    """Shared polar RK4 loop for booster_landing / powered_descent / atmospheric_reentry."""
    disp = disp or Dispersion()
    R, mu = body["R"], body["mu"]
    res = FlightResult(phase, "timeout", "", 0.0)
    t = 0.0
    fuel = stage["fuel_t"]
    isp_base = ISP_BASE[stage["propellant"]]
    n_eng = stage["engine_count"]
    last_g = 0.0
    state_ctx: dict = {}
    try:
        while t < max_time_s:
            r, th, vr, vt, m = st
            alt = r - R
            rho, p, a_snd, h = atmosphere(body, alt, elevation_m, disp.atm)
            v_rel_t = vt - v_rot * (r / R)
            v_air = math.hypot(vr, v_rel_t)
            q = 0.5 * rho * v_air * v_air
            isp_vac, eta = nozzle(isp_base, stage["nozzle_expansion_ratio"], p)
            f_eng = stage["thrust_per_engine_kn"] * eta * disp.thrust
            downrange = th * R
            telem = {
                "phase": phase, "body_id": body.get("id", "earth"), "t": t, "alt_m": alt, "r_m": r,
                "body_radius_m": R, "body_mu_m3_s2": mu, "body_g_ms2": body["g0"], "gravity_ms2": body["g0"],
                "local_g_ms2": mu / (r * r), "rot_vel_ms": v_rot, "escape_vel_ms": math.sqrt(2 * mu / r),
                "target_alt_m": 0.0, "downrange_m": downrange, "pad_error_m": abs(downrange - pad_downrange_m),
                "v_radial_ms": vr, "v_tangential_ms": vt, "v_rel_tangential_ms": v_rel_t,
                "v_surface_ms": math.hypot(vr, v_rel_t), "v_air_ms": v_air, "wind_shear_ms": 0.0,
                "orbital_speed_ms": math.hypot(vr, vt), "speed_ms": math.hypot(vr, v_rel_t),
                "mach": v_air / a_snd, "dyn_pressure_pa": q, "atm_pressure_pa": p, "aoa_deg": 0.0,
                "heat_flux_wm2": heat_fn(rho, v_air) if heat_fn else 0.0, "g_load": last_g,
                "mass_t": m / 1000.0, "stage_idx": 0, "stage_fuel_t": fuel, "engine_count": n_eng,
                "single_engine_thrust_kn": f_eng, "min_throttle": 0.32, "max_thrust_kn": f_eng * n_eng,
                "isp_eff_s": isp_vac * eta, "nozzle_eps": stage["nozzle_expansion_ratio"], "fairing_attached": False,
            }
            if extra_telem:
                telem.update(extra_telem(telem, state_ctx))
            cmd = program.run(telem)
            res.max_ops_step = max(res.max_ops_step, program.ops_call)
            thr = _throttle(cmd)
            pitch = _num(cmd, "pitch_deg", 90.0, pitch_range[0], pitch_range[1])
            n_act = int(_num(cmd, "active_engines", n_eng, 1, n_eng))
            if extra_cmd:
                extra_cmd(cmd, telem, state_ctx)
            f_n = f_eng * 1000.0 * thr * n_act if (thr > 0 and fuel > 0) else 0.0
            mdot = f_n / (isp_vac * eta * G0) if f_n > 0 else 0.0
            if mdot > 0 and mdot * DT > fuel * 1000.0:
                k = fuel * 1000.0 / (mdot * DT)
                f_n *= k
                mdot *= k
            pr = math.radians(pitch)

            def deriv(s):
                rr, _th, vvr, vvt, mm = s
                aa = rr - R
                rh = atmosphere(body, aa, elevation_m, disp.atm)[0]
                vrt = vvt - v_rot * (rr / R)
                va = math.hypot(vvr, vrt)
                ax_aero, ar_aero = drag_fn(rh, va, vvr, vrt, mm, state_ctx) if drag_fn and va > 1e-6 else (0.0, 0.0)
                ar = (f_n * math.sin(pr) + ar_aero) / mm - mu / (rr * rr) + vvt * vvt / rr
                at = (f_n * math.cos(pr) + ax_aero) / mm - vvr * vvt / rr
                return [vvr, vvt / rr - v_rot / R, ar, at, -mdot]

            st = _rk4(st, deriv)
            fuel = max(0.0, fuel - mdot * DT / 1000.0)
            t += DT
            r, th, vr, vt, m = st
            alt = r - R
            rho = atmosphere(body, alt, elevation_m, disp.atm)[0]
            v_rel_t = vt - v_rot * (r / R)
            v_air = math.hypot(vr, v_rel_t)
            q = 0.5 * rho * v_air * v_air
            ax_aero, ar_aero = drag_fn(rho, v_air, vr, v_rel_t, m, state_ctx) if drag_fn and v_air > 1e-6 else (0, 0)
            last_g = math.hypot(f_n * math.cos(pr) + ax_aero, f_n * math.sin(pr) + ar_aero) / (m * G0)
            heat = heat_fn(rho, v_air) if heat_fn else 0.0
            res.peak_q_pa = max(res.peak_q_pa, q)
            res.peak_g = max(res.peak_g, last_g)
            res.peak_heat_wm2 = max(res.peak_heat_wm2, heat)
            if record and int(t * 2) % 4 == 0:
                res.trace.append(dict(t=t, alt=alt, vr=vr, vrel=v_rel_t, q=q, g=last_g, pitch=pitch, thr=thr,
                                      fuel=fuel, dr=th * R))
            if limits:
                limits(q, last_g, heat, state_ctx, alt)
            if alt <= 0.0:
                v_td = math.hypot(vr, v_rel_t)
                ok, msg = touchdown_ok(v_td, th * R, state_ctx)
                res.outcome = "landed" if ok else "crash"
                res.diagnostic = msg
                break
        else:
            res.diagnostic = f"no touchdown within {max_time_s:.0f} s"
    except _Fail as f:
        res.outcome, res.diagnostic = f.outcome, str(f)
    except VmError as e:
        res.outcome, res.diagnostic = "vm_error", str(e)
    res.t = t
    res.propellant_remaining_t = fuel
    res.extra.update({k: v for k, v in state_ctx.items() if isinstance(v, (int, float, str, bool))})
    return res


def simulate_booster(program: Program, sep: dict, *, v_rot: float, elevation_m: float = 3.0,
                     disp: Dispersion | None = None, record: bool = False, max_time_s: float = 1200.0) -> FlightResult:
    """docs s4.2 booster recovery drag + s4.3 booster limits. sep = stage-1 state at separation."""
    body = dict(BODIES["earth"], id="earth")
    stage = dict(sep["stage"], fuel_t=sep["fuel_t"])
    a_ref = min(28.0, max(7.0, 6.5 + 0.045 * stage["propellant_mass_t"]))
    m0 = (stage["dry_mass_t"] + sep["fuel_t"]) * 1000.0
    st = [sep["r"], sep["th"], sep["vr"], sep["vt"], m0]

    def drag_fn(rho, va, vr, vrt, m, ctx):
        d = 0.5 * rho * va * va * 1.15 * a_ref
        return -d * vrt / va, -d * vr / va

    def heat_fn(rho, va):
        return body["k_sg"] * math.sqrt(rho / 2.0) * va ** 3

    def limits(q, g, heat, ctx, alt):
        if q > 72_000.0:
            raise _Fail("rud_max_q", f"booster Q {q:.0f} Pa > 72 kPa at {alt / 1000:.1f} km")
        if g > 14.5:
            raise _Fail("rud_g_load", f"booster load {g:.1f} g > 14.5 g")

    def touchdown_ok(v, downrange, ctx):
        zone = "RTLS" if abs(downrange) <= 1500.0 else "ASDS" if 20_000.0 <= downrange <= 680_000.0 else None
        if v > 3.5:
            return False, f"touchdown {v:.2f} m/s > 3.5 m/s at {downrange / 1000:.1f} km"
        if zone is None:
            return False, f"touchdown outside RTLS/ASDS zones ({downrange / 1000:.1f} km downrange)"
        return True, f"booster landed {zone} at {downrange / 1000:.1f} km, {v:.2f} m/s"

    res = _descent_loop(program, "booster_landing", body, st, v_rot=v_rot, stage=stage, elevation_m=elevation_m,
                        disp=disp, max_time_s=max_time_s, drag_fn=drag_fn, record=record, limits=limits,
                        touchdown_ok=touchdown_ok, heat_fn=heat_fn)
    return res


def booster_stand_state(lat_deg=28.57, az_deg=45.0) -> dict:
    """docs_flight-vm s4.1: standalone booster_landing starts at 62 km, 95 km downrange, v_r=+380, v_t=v_rot+1550."""
    v_rot = 465.1 * math.cos(math.radians(lat_deg)) * math.sin(math.radians(az_deg))
    R = BODIES["earth"]["R"]
    s1 = dict(STARTER_LIFTER["stages"][0], propellant="methalox")
    return dict(r=R + 62_000.0, th=95_000.0 / R, vr=380.0, vt=v_rot + 1550.0, fuel_t=0.12 * 410.0, stage=s1,
                v_rot=v_rot)


def simulate_powered_descent(program: Program, *, body_id="moon", alt_m=15_000.0, v_horiz_ms=1690.0,
                             lander=None, slope_deg=8.0, boulder=0.1, record=False,
                             max_time_s=1500.0) -> FlightResult:
    """Airless powered descent from a 15 km periapsis (ASSUMED start state) to touchdown."""
    body = dict(BODIES[body_id], id=body_id)
    lander = lander or {"propellant": "methalox", "engine_count": 2, "thrust_per_engine_kn": 30.0,
                        "nozzle_expansion_ratio": 40.0, "dry_mass_t": 6.0, "fuel_t": 8.0}
    stage = dict(lander)
    v_rot = body["rot"]
    st = [body["R"] + alt_m, 0.0, 0.0, v_rot + v_horiz_ms, (lander["dry_mass_t"] + lander["fuel_t"]) * 1000.0]
    micro = body["g0"] < 0.05

    def extra_telem(tl, ctx):
        return {"terrain_slope_deg": slope_deg, "boulder_hazard": boulder,
                "anchor_required_above_ms": 0.0 if not micro else 0.01,
                "anchor_grapple_armed": ctx.get("anchor", False),
                "max_touchdown_speed_ms": 7.5 if not micro else min(4.5, max(1.2, 0.45 * tl["escape_vel_ms"]))}

    def extra_cmd(cmd, tl, ctx):
        div = _num(cmd, "divert_cmd_ms", 0.0, 0.0, 12.0)
        if tl["alt_m"] < 800.0:
            ctx["eff_slope"] = max(0.0, min(ctx.get("eff_slope", slope_deg), slope_deg - 1.5 * div))
        if cmd.get("anchor_grapple") and tl["alt_m"] < 40.0:
            ctx["anchor"] = True

    def touchdown_ok(v, dr, ctx):
        lim = 7.5 if not micro else min(4.5, max(1.2, 0.45 * math.sqrt(2 * body["mu"] / body["R"])))
        slope = ctx.get("eff_slope", slope_deg)
        if v > lim:
            return False, f"touchdown {v:.2f} m/s > {lim:.2f} m/s"
        if slope > 28.0:
            return False, f"effective slope {slope:.1f} deg > 28 deg"
        if micro and not ctx.get("anchor"):
            return False, "microgravity touchdown without anchor_grapple"
        return True, f"landed at {v:.2f} m/s, slope {slope:.1f} deg, {dr / 1000:.1f} km downrange"

    return _descent_loop(program, "powered_descent", body, st, v_rot=v_rot, stage=stage, max_time_s=max_time_s,
                         record=record, touchdown_ok=touchdown_ok, extra_telem=extra_telem, extra_cmd=extra_cmd)


def simulate_reentry(program: Program, *, capsule=None, entry_alt_m=120_000.0, entry_speed_ms=None,
                     entry_fpa_deg=-3.5, record=False, disp=None, max_time_s=3600.0) -> FlightResult:
    """docs s4.3 atmospheric reentry: Sutton-Graves + Tauber-Sutton heating, ablation, lifting control."""
    body = dict(BODIES["earth"], id="earth")
    capsule = capsule or {"mass_t": 9.0, "shield_d_m": 4.0, "ablator_t": 0.6, "lift_to_drag": 0.3,
                          "has_chutes": True, "chute_max_mass_t": 14.0,
                          "propellant": "methalox", "engine_count": 1, "thrust_per_engine_kn": 1.0,
                          "nozzle_expansion_ratio": 8.0, "fuel_t": 0.0}
    R, mu = body["R"], body["mu"]
    r0 = R + entry_alt_m
    v0 = entry_speed_ms or 1.03 * math.sqrt(mu / r0)
    fpa = math.radians(entry_fpa_deg)
    v_rot = 0.0
    st = [r0, 0.0, v0 * math.sin(fpa), v0 * math.cos(fpa), capsule["mass_t"] * 1000.0]
    d = capsule["shield_d_m"]
    rn = max(0.5, 0.45 * d)
    a_s = math.pi * (d / 2) ** 2
    ctx_init = {"ablator_t": capsule["ablator_t"], "aoa": 0.0, "bank": 0.0, "chutes": False}
    chute_cda = 2 * 14_000.0 * G0 / (1.225 * 49.0)   # ASSUMED: 14 t lands at 7 m/s

    def heat_fn(rho, va):
        qc = body["k_sg"] * math.sqrt(rho / rn) * va ** 3
        qr = 1.6e4 * (rho / 0.002) ** 1.2 * ((va - 8500.0) / 1800.0) ** 5 * min(4.0, rn) if va > 9500 else 0.0
        return qc + qr

    def drag_fn(rho, va, vr, vrt, m, ctx):
        cd = 1.35 + 0.95 * (abs(ctx["aoa"]) / 30.0)
        dmag = 0.5 * rho * va * va * cd * a_s
        if ctx["chutes"]:
            # ASSUMED: chute force capped at 4 g (reefed opening); keeps the 0.5 s RK4 stable
            dmag += min(0.5 * rho * va * va * chute_cda, 4.0 * G0 * m)
        lift = dmag * capsule["lift_to_drag"] * (ctx["aoa"] / 30.0) * math.cos(math.radians(ctx["bank"])) \
            if not ctx["chutes"] else 0.0
        ux, ur = vrt / va, vr / va                     # velocity unit (tangential, radial)
        nx, nr = -ur, ux                               # 90 deg "up" from velocity in the vertical plane
        if nr < 0:
            nx, nr = -nx, -nr
        return -dmag * ux + lift * nx, -dmag * ur + lift * nr

    def extra_telem(tl, ctx):
        if not ctx:
            ctx.update(ctx_init)
        h = heat_fn(atmosphere(body, tl["alt_m"])[0], tl["v_air_ms"])
        return {"ablator_remaining_t": ctx["ablator_t"], "chutes_deployed": ctx["chutes"],
                "chute_max_mass_t": capsule["chute_max_mass_t"] if capsule["has_chutes"] else 0.0,
                "max_touchdown_speed_ms": 8.0, "convective_heat_wm2": h, "radiative_heat_wm2": 0.0,
                "heat_flux_wm2": h}

    def extra_cmd(cmd, tl, ctx):
        ctx["aoa"] = _num(cmd, "aoa_cmd_deg", 0.0, -30.0, 30.0)
        ctx["bank"] = _num(cmd, "bank_deg", 0.0, -180.0, 180.0)
        q = tl["heat_flux_wm2"]
        if q > 140_000.0:
            ctx["ablator_t"] -= (q - 140_000.0) * a_s / 1.8e7 * DT / 1000.0
        if ctx["ablator_t"] <= 0 and q > 220_000.0:
            raise _Fail("rud_burn_through", f"ablator exhausted at {q / 1000:.0f} kW/m^2")
        if capsule["has_chutes"] and not ctx["chutes"] and tl["alt_m"] < 7000 and tl["v_air_ms"] < 250 \
                and tl["mass_t"] <= capsule["chute_max_mass_t"]:
            ctx["chutes"] = True

    def limits(q, g, heat, ctx, alt):
        if g > 14.5:
            raise _Fail("rud_g_load", f"load {g:.1f} g > 14.5 g")

    def touchdown_ok(v, dr, ctx):
        if v > 8.0:
            return False, f"touchdown {v:.2f} m/s > 8 m/s"
        return True, f"splashdown {v:.2f} m/s, {dr / 1000:.0f} km downrange, ablator left {ctx['ablator_t']:.3f} t"

    stage = {k: capsule[k] for k in ("propellant", "engine_count", "thrust_per_engine_kn", "nozzle_expansion_ratio",
                                     "fuel_t")}
    st[4] = (capsule["mass_t"] + capsule["fuel_t"]) * 1000.0
    return _descent_loop(program, "atmospheric_reentry", body, st, v_rot=v_rot, stage=stage, disp=disp,
                         max_time_s=max_time_s, drag_fn=drag_fn, record=record, limits=limits,
                         touchdown_ok=touchdown_ok, extra_telem=extra_telem, extra_cmd=extra_cmd, heat_fn=heat_fn)


# --------------------------------------------------------------------------------------------- docking
def simulate_docking(program: Program, *, x0=40.0, y0=-400.0, vx0=0.0, vy0=0.0, alt_km=400.0,
                     max_rcs_accel=0.2, rcs_fuel_t=0.3, mass_t=12.0, record=False, max_time_s=900.0) -> FlightResult:
    """docs s4.3 Clohessy-Wiltshire docking in the Hill frame; hard capture <= 2.2 m, <= 0.45 m/s, cone <= 18 deg."""
    mu, R = BODIES["earth"]["mu"], BODIES["earth"]["R"]
    a = R + alt_km * 1000.0
    n = math.sqrt(mu / a ** 3)
    st = [x0, y0, vx0, vy0]
    fuel = rcs_fuel_t
    t = 0.0
    res = FlightResult("orbital_docking", "timeout", "", 0.0)
    try:
        while t < max_time_s:
            x, y, vx, vy = st
            rng = math.hypot(x, y)
            closing = -(x * vx + y * vy) / rng if rng > 1e-9 else 0.0
            cone = math.degrees(math.atan2(abs(x), -y)) if y < 0 else 180.0
            telem = {"phase": "orbital_docking", "t": t, "rel_x_m": x, "rel_y_m": y, "rel_vx_ms": vx, "rel_vy_ms": vy,
                     "range_m": rng, "closing_speed_ms": closing, "cone_angle_deg": cone, "mean_motion_rad_s": n,
                     "max_rcs_accel_ms2": max_rcs_accel, "rcs_fuel_t": fuel, "mass_t": mass_t,
                     "speed_ms": math.hypot(vx, vy)}
            if rng <= 2.2:
                spd = math.hypot(vx, vy)
                if spd <= 0.45 and cone <= 18.0:
                    res.outcome, res.diagnostic = "docked", f"hard capture at T+{t:.1f}s, {spd:.2f} m/s, cone {cone:.1f}"
                else:
                    res.outcome, res.diagnostic = "collision", f"contact at {spd:.2f} m/s, cone {cone:.1f} deg"
                break
            cmd = program.run(telem)
            res.max_ops_step = max(res.max_ops_step, program.ops_call)
            tx = _num(cmd, "thrust_x", 0.0, -1.0, 1.0)
            ty = _num(cmd, "thrust_y", 0.0, -1.0, 1.0)
            if fuel <= 0:
                tx = ty = 0.0
            ax, ay = tx * min(0.45, max_rcs_accel), ty * min(0.45, max_rcs_accel)
            fuel = max(0.0, fuel - mass_t * 1000.0 * math.hypot(ax, ay) * DT / (290.0 * G0) / 1000.0)

            def deriv(s):
                xx, yy, vvx, vvy = s
                return [vvx, vvy, 3 * n * n * xx + 2 * n * vvy + ax, -2 * n * vvx + ay]

            st = _rk4(st, deriv)
            t += DT
            if record and int(t * 2) % 10 == 0:
                res.trace.append(dict(t=t, x=st[0], y=st[1], vx=st[2], vy=st[3], fuel=fuel))
        else:
            res.diagnostic = "no capture within 900 s"
    except _Fail as f:
        res.outcome, res.diagnostic = f.outcome, str(f)
    except VmError as e:
        res.outcome, res.diagnostic = "vm_error", str(e)
    res.t = t
    res.propellant_remaining_t = fuel
    return res

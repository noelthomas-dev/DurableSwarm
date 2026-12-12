"""Flight dispatcher: one entry point for every FlightPhase.

`run_flight(phase, blueprint, program=..., ...)` is used by both the HITL flight
qualification stand and live `launch_transit` flights. It returns a dict whose
keys match the `flight_playback` packet data (docs_protocol §5.6) plus:

* `success` (bool) and `stand_outcome` (e.g. orbit_achieved, landed_rtls,
  landed, docked, rud_max_q, crashed, script_error, vm_error, timeout ...)
* `stage_propellant_remaining_t`, `final_stage_idx`, `booster_outcome` ...

`program` / `booster_program` are compiled `vm.Program` objects (or None).
"""

from __future__ import annotations

import math

from .ascent_rk4 import simulate_ascent
from .docking_cw import simulate_docking
from .edl import booster_landing_initial_state, simulate_booster, simulate_powered_descent, simulate_reentry
from .flight_common import ScriptRunner, body_ctx, dispersions

PHASES = ("ascent", "booster_landing", "atmospheric_reentry", "powered_descent", "orbital_docking")
BOOSTER_STANDALONE_FUEL_FRAC = 0.12   # INVENTED
REENTRY_DEFAULT_FUEL_FRAC = 0.05      # INVENTED
DESCENT_DEFAULT_FUEL_FRAC = 0.60      # INVENTED


def _blank(phase: str) -> dict:
    return {
        "phase": phase, "outcome": "failure", "stand_outcome": None, "success": False, "diagnostic": "",
        "flight_time_s": 0.0, "peak_q_pa": 0.0, "peak_mach": 0.0, "peak_g_load": 0.0, "peak_heat_wm2": 0.0,
        "achieved_apoapsis_m": None, "achieved_periapsis_m": None, "achieved_inclination_deg": None,
        "booster_recovered": False, "booster_touchdown_ms": None, "booster_pad_error_m": None,
        "delta_v_expended_ms": 0.0, "propellant_used_t": 0.0, "propellant_remaining_t": 0.0,
        "events": [], "telemetry": [], "booster_telemetry": [],
    }


def run_flight(phase: str, blueprint: dict, **kwargs) -> dict:
    """Run one flight; numerical blow-ups become outcome `numerical_divergence` instead of raising."""
    try:
        return _run_flight(phase, blueprint, **kwargs)
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("unknown phase"):
            raise
        res = _blank(phase)
        res.update(stand_outcome="numerical_divergence", diagnostic=f"Integrator diverged: {exc}")
        return res


def _run_flight(phase: str, blueprint: dict, *, program=None, booster_program=None, body_id: str = "earth",
               spaceport: dict | None = None, launch_azimuth_deg: float | None = None,
               target_alt_m: float = 400_000.0, target_inc_deg: float | None = None, wind_shear_ms: float = 0.0,
               payload_mass_t: float = 0.0, fuel_fraction: float | None = None,
               propellant_load: dict | list | None = None, dispersion_seed=None, entry_speed_ms: float | None = None,
               entry_fpa_deg: float | None = None, terrain: dict | None = None, trace_every_s: float = 2.0) -> dict:
    if phase not in PHASES:
        raise ValueError(f"unknown phase {phase!r}")
    payload = max(0.0, min(5_000.0, float(payload_mass_t or 0.0)))
    ctx = body_ctx(body_id, spaceport, launch_azimuth_deg, terrain)
    disp = dispersions(dispersion_seed)
    stages = blueprint.get("stages") or []
    caps = [float(s["propellant_mass_t"]) for s in stages]

    def load_for(default_frac: float) -> list[float]:
        if propellant_load is not None:
            if isinstance(propellant_load, dict):
                return [min(caps[i], float(propellant_load.get(i, propellant_load.get(str(i), 0.0)))) for i in range(len(caps))]
            return [min(caps[i], float(propellant_load[i])) for i in range(len(caps))]
        frac = default_frac if fuel_fraction is None else max(0.0, min(1.0, float(fuel_fraction)))
        return [c * frac for c in caps]

    runner = ScriptRunner(program.fork()) if program is not None else None
    booster_runner = ScriptRunner(booster_program.fork()) if booster_program is not None else None
    res = _blank(phase)

    if phase == "ascent":
        if not stages:
            res.update(stand_outcome="no_propulsion", diagnostic="Blueprint has no propulsive stages")
            return res
        out = simulate_ascent(blueprint, ctx, runner, target_alt_m=target_alt_m, payload_mass_t=payload,
                              stage_prop=load_for(1.0), wind_shear_ms=wind_shear_ms, disp=disp,
                              booster_runner=booster_runner, trace_every_s=trace_every_s)
        res.update(out)
        if target_inc_deg is not None and out.get("achieved_inclination_deg") is not None:
            res["target_inclination_deg"] = target_inc_deg
            res["inclination_error_deg"] = round(abs(out["achieved_inclination_deg"] - target_inc_deg), 3)
        return res

    if phase == "booster_landing":
        if not stages:
            res.update(stand_outcome="no_propulsion", diagnostic="Blueprint has no stages")
            return res
        s1 = stages[0]
        r = runner or booster_runner
        init = booster_landing_initial_state(ctx)
        init["fuel_t"] = load_for(BOOSTER_STANDALONE_FUEL_FRAC)[0]
        b = simulate_booster(s1, ctx, r, init, disp=disp, trace_every_s=trace_every_s)
        res.update(
            outcome="success" if b["recovered"] else "failure", stand_outcome=b["outcome"], success=b["recovered"],
            diagnostic=b["events"][-1] if b["events"] else b["outcome"], flight_time_s=b["flight_time_s"],
            peak_q_pa=b["peak_q_pa"], booster_recovered=b["recovered"], booster_touchdown_ms=b["touchdown_ms"],
            booster_pad_error_m=b["pad_error_m"], propellant_used_t=round(init["fuel_t"] - b["fuel_remaining_t"], 3),
            propellant_remaining_t=b["fuel_remaining_t"], events=b["events"], telemetry=b["telemetry"],
            booster_telemetry=b["telemetry"], landing_site=b["landing_site"], downrange_m=b["downrange_m"],
            ops_used=r.ops_total,
        )
        return res

    if phase == "atmospheric_reentry":
        fuel = load_for(REENTRY_DEFAULT_FUEL_FRAC)[-1] if caps else 0.0
        o = simulate_reentry(blueprint, ctx, runner, payload_mass_t=payload, fuel_t=fuel, entry_speed_ms=entry_speed_ms,
                             entry_fpa_deg=entry_fpa_deg, disp=disp, trace_every_s=trace_every_s)
    elif phase == "powered_descent":
        fuel = load_for(DESCENT_DEFAULT_FUEL_FRAC)[-1] if caps else 0.0
        o = simulate_powered_descent(blueprint, ctx, runner, payload_mass_t=payload, fuel_t=fuel, terrain=terrain,
                                     disp=disp, trace_every_s=trace_every_s)
    else:
        o = simulate_docking(blueprint, ctx, runner, payload_mass_t=payload, trace_every_s=trace_every_s)
    res.update({k: v for k, v in o.items() if k != "outcome"})
    res["stand_outcome"] = o["outcome"]
    res["outcome"] = "success" if o["success"] else "failure"
    res["ops_used"] = runner.ops_total
    return res


def describe(result: dict) -> str:
    """One-line summary for receipts / logs."""
    if result.get("phase") == "ascent" and result.get("success"):
        return result["diagnostic"]
    so = result.get("stand_outcome")
    return f"{result.get('phase')} {so}: {result.get('diagnostic', '')}".strip()


__all__ = ["run_flight", "describe", "PHASES", "math"]

"""Shared helpers for the 0.5 s polar RK4 flight engines.

* `BodyCtx`: radius, mu, rotation assist, atmosphere flags for one flight.
* `apsides()`: vis-viva orbital elements (docs_physics §4.1) used by the
  server-side success checks (the script must derive them itself; telem never
  contains apoapsis/periapsis).
* `base_telem()`: a dict holding EVERY raw telem key listed in
  docs_flight-vm §2.1, filled with neutral defaults; each engine updates the
  dynamic keys every step.
* `call_script()`: runs one VM step with budgets and converts failures.
* `num_cmd()`: command range validation shared by all phases.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from server_impl.vm import FLIGHT_MEM_BYTES, FLIGHT_OPS_PER_FLIGHT, FLIGHT_OPS_PER_STEP, VmError

from .constants import BODIES, G0_MS2, MIN_THROTTLE

# INVENTED physical data for microgravity bodies (docs give only g0).
MICRO_BODIES = {
    "mars_phobos": dict(g0=0.0057, radius_km=11.1),
    "mars_deimos": dict(g0=0.0030, radius_km=6.2),
    "trojan": dict(g0=0.020, radius_km=40.0),
    "nea": dict(g0=0.0010, radius_km=0.8),
}


@dataclass
class BodyCtx:
    body_id: str
    R: float              # m
    mu: float             # m^3/s^2
    g0: float
    lat_deg: float
    lon_deg: float
    elevation_m: float
    azimuth_deg: float
    v_rot: float          # rotational assist along azimuth (m/s)
    atm_top_m: float
    has_atm: bool
    k_sg: float
    parking_alt_m: float
    min_safe_peri_m: float
    v_circ_ms: float
    extra: dict = field(default_factory=dict)

    @property
    def microgravity(self) -> bool:
        return self.g0 < 0.05


def resolve_body(body_id: str) -> tuple[str, dict]:
    if body_id in BODIES:
        return body_id, BODIES[body_id]
    key = body_id
    for k in MICRO_BODIES:
        if body_id.startswith(k) or body_id.endswith(k.split("_")[-1]):
            key = k
            break
    if key in MICRO_BODIES:
        m = MICRO_BODIES[key]
        R = m["radius_km"] * 1000.0
        mu = m["g0"] * R * R
        return key, dict(g0=m["g0"], radius_km=m["radius_km"], rot_vel_ms=0.0, temp0_k=200.0, rho0=0.0, h_scale_m=0.0,
                         atm_top_km=0.0, k_sg=0.0, parking_alt_km=max(1.0, m["radius_km"] * 0.5),
                         min_safe_peri_km=max(5.0, 0.45 * max(1.0, m["radius_km"] * 0.5)),
                         v_circ_ms=math.sqrt(mu / R), gamma_r=None, mu=mu)
    return "earth", BODIES["earth"]


def body_ctx(body_id: str = "earth", spaceport: dict | None = None, launch_azimuth_deg: float | None = None,
             terrain: dict | None = None) -> BodyCtx:
    bid, b = resolve_body(body_id or "earth")
    lat = lon = elev = 0.0
    if spaceport and bid == "earth":
        lat = float(spaceport.get("lat_deg", 0.0))
        lon = float(spaceport.get("lon_deg", 0.0))
        elev = float(spaceport.get("elevation_m", 0.0))
    elif terrain:
        lat = float(terrain.get("lat_deg", 0.0))
        lon = float(terrain.get("lon_deg", 0.0))
        elev = float(terrain.get("elevation_m", 0.0))
    az = 90.0 if launch_azimuth_deg is None else float(launch_azimuth_deg)
    rot_eq = 465.1 if bid == "earth" else b["rot_vel_ms"]
    v_rot = rot_eq * math.cos(math.radians(lat)) * math.sin(math.radians(az))
    atm_top = b["atm_top_km"] * 1000.0
    has_atm = b["rho0"] > 0 and atm_top > 0
    parking = b["parking_alt_km"] * 1000.0
    min_peri = (atm_top + 35_000.0) if has_atm else max(5_000.0, 0.45 * parking)
    return BodyCtx(bid, b["radius_km"] * 1000.0, b["mu"], b["g0"], lat, lon, elev, az, v_rot, atm_top, has_atm,
                   b["k_sg"], parking, min_peri, b["v_circ_ms"])


def apsides(r: float, vr: float, vt: float, mu: float, R: float) -> tuple[float, float, float, float]:
    """(apoapsis_alt_m, periapsis_alt_m, ecc, energy) from vis-viva."""
    E = 0.5 * (vr * vr + vt * vt) - mu / r
    h = r * vt
    e = math.sqrt(max(0.0, 1.0 + 2.0 * E * h * h / (mu * mu)))
    if E < 0:
        a = -mu / (2.0 * E)
        return a * (1.0 + e) - R, a * (1.0 - e) - R, e, E
    p = h * h / mu
    return math.inf, p / (1.0 + e) - R, e, E


def dispersions(seed) -> tuple[float, float, float]:
    """(atm_disp, thrust_disp, wind_disp); nominal (1, 1, 0) when seed is None."""
    if seed is None:
        return 1.0, 1.0, 0.0
    rng = random.Random(int(seed))
    return rng.uniform(0.985, 1.015), rng.uniform(0.990, 1.010), rng.uniform(-1.0, 1.0)


TELEM_KEYS = [
    # kinematics & planetary constants
    "phase", "body_id", "t", "alt_m", "r_m", "body_radius_m", "body_mu_m3_s2", "body_g_ms2", "gravity_ms2",
    "local_g_ms2", "rot_vel_ms", "escape_vel_ms", "target_alt_m", "downrange_m", "pad_error_m", "v_radial_ms",
    "v_tangential_ms", "v_rel_tangential_ms", "v_surface_ms", "v_air_ms", "wind_shear_ms", "orbital_speed_ms",
    "speed_ms",
    # aero, thermal, propulsion
    "mach", "dyn_pressure_pa", "max_q_limit_pa", "aoa_deg", "atm_pressure_pa", "heat_flux_wm2",
    "convective_heat_wm2", "radiative_heat_wm2", "ablator_remaining_t", "g_load", "mass_t", "stage_idx",
    "stage_fuel_t", "engine_count", "single_engine_thrust_kn", "min_throttle", "max_thrust_kn", "isp_eff_s",
    "nozzle_eps", "fairing_attached",
    # EDL, terrain & CW docking
    "max_touchdown_speed_ms", "chutes_deployed", "chute_max_mass_t", "terrain_slope_deg", "boulder_hazard",
    "anchor_required_above_ms", "anchor_grapple_armed", "rel_x_m", "rel_y_m", "rel_vx_ms", "rel_vy_ms", "range_m",
    "closing_speed_ms", "cone_angle_deg", "mean_motion_rad_s", "max_rcs_accel_ms2", "rcs_fuel_t",
]

_BOOL_KEYS = {"fairing_attached", "chutes_deployed", "anchor_grapple_armed"}
_STR_KEYS = {"phase", "body_id"}


def base_telem(phase: str, ctx: BodyCtx, target_alt_m: float = 0.0) -> dict:
    t = {}
    for k in TELEM_KEYS:
        t[k] = False if k in _BOOL_KEYS else ("" if k in _STR_KEYS else 0.0)
    t.update(
        phase=phase, body_id=ctx.body_id, body_radius_m=ctx.R, body_mu_m3_s2=ctx.mu, body_g_ms2=ctx.g0,
        gravity_ms2=ctx.g0, rot_vel_ms=ctx.v_rot, target_alt_m=float(target_alt_m), min_throttle=MIN_THROTTLE,
        stage_idx=0, engine_count=0,
    )
    return t


def kinematics(t: dict, ctx: BodyCtx, r: float, theta: float, vr: float, vt: float, v_wind: float = 0.0,
               surface_relative_speed: bool = False) -> None:
    alt = r - ctx.R
    v_rel_t = vt - ctx.v_rot * (r / ctx.R)
    v_surf = math.hypot(vr, v_rel_t)
    v_air = math.hypot(vr, v_rel_t - v_wind)
    orb = math.hypot(vr, vt)
    t["alt_m"] = alt
    t["r_m"] = r
    t["local_g_ms2"] = ctx.mu / (r * r)
    t["escape_vel_ms"] = math.sqrt(2.0 * ctx.mu / r)
    t["downrange_m"] = theta * ctx.R
    t["pad_error_m"] = abs(theta * ctx.R)
    t["v_radial_ms"] = vr
    t["v_tangential_ms"] = vt
    t["v_rel_tangential_ms"] = v_rel_t
    t["v_surface_ms"] = v_surf
    t["v_air_ms"] = v_air
    t["wind_shear_ms"] = v_wind
    t["orbital_speed_ms"] = orb
    t["speed_ms"] = v_surf if surface_relative_speed else orb


class ScriptFailure(Exception):
    def __init__(self, outcome: str, message: str, line: int | None = None):
        super().__init__(message)
        self.outcome = outcome
        self.message = message
        self.line = line


class ScriptRunner:
    """Runs one program across a flight with per-step and per-flight op budgets."""

    def __init__(self, program):
        self.program = program
        self.mem: dict = {}
        self.ops_total = 0

    def step(self, telem: dict) -> dict:
        remaining = FLIGHT_OPS_PER_FLIGHT - self.ops_total
        if remaining <= 0:
            raise ScriptFailure("vm_error", "flight op budget (12,000,000) exhausted")
        try:
            out = self.program.run(telem, self.mem, min(FLIGHT_OPS_PER_STEP, remaining), FLIGHT_MEM_BYTES)
        except VmError as exc:
            self.ops_total += self.program.ops_used_last
            raise ScriptFailure("vm_error", exc.message, exc.line) from None
        self.ops_total += self.program.ops_used_last
        if not isinstance(out, dict):
            raise ScriptFailure("script_error", f"step() must return a dict, got {type(out).__name__}")
        return out


def num_cmd(cmd: dict, key: str, lo: float, hi: float, default: float | None) -> float | None:
    if key not in cmd or cmd[key] is None:
        return default
    v = cmd[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v):
        raise ScriptFailure("script_error", f"command {key!r} must be a number, got {v!r}")
    if v < lo - 1e-9 or v > hi + 1e-9:
        raise ScriptFailure("script_error", f"command {key!r}={v} outside allowed range {lo}..{hi}")
    return float(v)


def throttle_cmd(cmd: dict) -> float:
    """throttle: 0.0 | 0.32..1.0 (values in (0, 0.32) are lifted to the 0.32 deep-throttle floor)."""
    v = num_cmd(cmd, "throttle", 0.0, 1.0, 0.0)
    return float(v)


def engines_cmd(cmd: dict, n: int) -> int:
    if "active_engines" not in cmd or cmd["active_engines"] is None:
        return n
    v = cmd["active_engines"]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v):
        raise ScriptFailure("script_error", f"active_engines must be an integer 1..={n}")
    v = int(v)
    if not 1 <= v <= max(1, n):
        raise ScriptFailure("script_error", f"active_engines={v} outside 1..={n}")
    return v


def bool_cmd(cmd: dict, key: str) -> bool:
    v = cmd.get(key, False)
    if v is None:
        return False
    if not isinstance(v, (bool, int, float)):
        raise ScriptFailure("script_error", f"command {key!r} must be a bool")
    return bool(v)


def trace_point(t: dict, throttle: float, pitch: float) -> dict:
    return {
        "t": round(t["t"], 2), "alt_m": round(t["alt_m"], 1), "downrange_m": round(t["downrange_m"], 1),
        "v_radial_ms": round(t["v_radial_ms"], 2), "v_tangential_ms": round(t["v_tangential_ms"], 2),
        "speed_ms": round(t["speed_ms"], 2), "mass_t": round(t["mass_t"], 3), "q_pa": round(t["dyn_pressure_pa"], 1),
        "mach": round(t["mach"], 3), "g_load": round(t["g_load"], 3), "heat_wm2": round(t["heat_flux_wm2"], 1),
        "throttle": round(throttle, 3), "pitch_deg": round(pitch, 2), "stage_idx": t["stage_idx"],
        "stage_fuel_t": round(t["stage_fuel_t"], 3),
    }


def fmt_t(t: float) -> str:
    return f"T+{t:.1f}s"


__all__ = [
    "BodyCtx", "body_ctx", "apsides", "dispersions", "base_telem", "kinematics", "ScriptFailure", "ScriptRunner",
    "num_cmd", "throttle_cmd", "engines_cmd", "bool_cmd", "trace_point", "fmt_t", "TELEM_KEYS", "G0_MS2",
]

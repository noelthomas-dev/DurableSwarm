"""Clohessy-Wiltshire orbital docking (docs_physics §4.3).

    d2x/dt2 = 3 n^2 x + 2 n v_y + a_x
    d2y/dt2 = -2 n v_x + a_y        (|a_x|, |a_y| <= 0.45 m/s^2, Isp_rcs = 290 s)

Script returns {"thrust_x": -1..1, "thrust_y": -1..1}, scaled by
max_rcs_accel_ms2. Hard capture within 900 s: range <= 2.2 m, speed <= 0.45 m/s,
-Y V-bar cone angle deg(atan2(|x|, -y)) <= 18 deg.

INVENTED: initial relative state x=+12 m, y=-180 m, v=(0, +0.05) m/s; 0.12 t of
RCS propellant; contact outside the capture envelope = `collision`.
"""

from __future__ import annotations

import math

from .constants import DOCKING_CAPTURE_RANGE_M, DOCKING_CAPTURE_SPEED_MS, DOCKING_CONE_DEG, DOCKING_MAX_ACCEL_MS2, DOCKING_TIME_LIMIT_S, G0_MS2, ISP_RCS_S, RK4_DT_S
from .flight_common import ScriptFailure, ScriptRunner, base_telem, fmt_t, num_cmd

RCS_FUEL_T = 0.12


def simulate_docking(bp: dict, ctx, runner: ScriptRunner, *, payload_mass_t: float = 0.0, trace_every_s: float = 2.0) -> dict:
    a_orbit = ctx.R + ctx.parking_alt_m
    n = math.sqrt(ctx.mu / a_orbit ** 3)
    stage = bp["stages"][-1] if bp.get("stages") else None
    mass_t = max(2.0, (stage["dry_mass_t"] if stage else 0.0) + float(bp.get("bus_mass_t", 0.0)) + payload_mass_t)
    fuel = RCS_FUEL_T
    x, y, vx, vy = 12.0, -180.0, 0.0, 0.05
    t = 0.0
    telem = base_telem("orbital_docking", ctx, ctx.parking_alt_m)
    v_orb = math.sqrt(ctx.mu / a_orbit)
    telem.update(alt_m=ctx.parking_alt_m, r_m=a_orbit, local_g_ms2=ctx.mu / a_orbit ** 2,
                 escape_vel_ms=math.sqrt(2 * ctx.mu / a_orbit), v_tangential_ms=v_orb, orbital_speed_ms=v_orb,
                 speed_ms=v_orb, mean_motion_rad_s=n, max_rcs_accel_ms2=DOCKING_MAX_ACCEL_MS2)
    events = [f"{fmt_t(0)} Docking approach start: x={x:.1f} m, y={y:.1f} m"]
    trace: list[dict] = []
    next_trace = 0.0
    outcome, diag = None, ""
    ax = ay = 0.0
    min_range = math.hypot(x, y)
    while True:
        rng = math.hypot(x, y)
        min_range = min(min_range, rng)
        speed = math.hypot(vx, vy)
        cone = math.degrees(math.atan2(abs(x), -y))
        if rng <= DOCKING_CAPTURE_RANGE_M:
            if speed <= DOCKING_CAPTURE_SPEED_MS and cone <= DOCKING_CONE_DEG:
                outcome, diag = "docked", f"Hard capture at {fmt_t(t)}: range {rng:.2f} m, {speed:.3f} m/s, cone {cone:.1f} deg"
            else:
                outcome, diag = "collision", f"Contact outside capture envelope: {speed:.3f} m/s, cone {cone:.1f} deg"
            break
        if t >= DOCKING_TIME_LIMIT_S:
            outcome, diag = "timeout", f"No hard capture within 900 s (closest {min_range:.1f} m)"
            break
        closing = -(x * vx + y * vy) / rng if rng > 0 else 0.0
        telem.update(t=t, rel_x_m=x, rel_y_m=y, rel_vx_ms=vx, rel_vy_ms=vy, range_m=rng, closing_speed_ms=closing,
                     cone_angle_deg=cone, rcs_fuel_t=fuel, mass_t=mass_t + fuel)
        if t >= next_trace:
            trace.append({"t": round(t, 2), "rel_x_m": round(x, 3), "rel_y_m": round(y, 3), "rel_vx_ms": round(vx, 4),
                          "rel_vy_ms": round(vy, 4), "range_m": round(rng, 3), "cone_angle_deg": round(cone, 2),
                          "thrust_x": round(ax / DOCKING_MAX_ACCEL_MS2, 3), "thrust_y": round(ay / DOCKING_MAX_ACCEL_MS2, 3),
                          "rcs_fuel_t": round(fuel, 5)})
            next_trace += trace_every_s
        try:
            cmd = runner.step(dict(telem))
            tx = num_cmd(cmd, "thrust_x", -1.0, 1.0, 0.0)
            ty = num_cmd(cmd, "thrust_y", -1.0, 1.0, 0.0)
        except ScriptFailure as exc:
            outcome, diag = exc.outcome, exc.message + (f" (line {exc.line})" if exc.line else "")
            break
        if fuel > 0:
            ax, ay = tx * DOCKING_MAX_ACCEL_MS2, ty * DOCKING_MAX_ACCEL_MS2
            a_mag = math.hypot(ax, ay)
            fuel = max(0.0, fuel - (mass_t + fuel) * a_mag * RK4_DT_S / (ISP_RCS_S * G0_MS2))
        else:
            ax = ay = 0.0

        def f(s):
            sx, sy, svx, svy = s
            return (svx, svy, 3 * n * n * sx + 2 * n * svy + ax, -2 * n * svx + ay)

        s = (x, y, vx, vy)
        dt = RK4_DT_S
        k1 = f(s)
        k2 = f(tuple(s[i] + 0.5 * dt * k1[i] for i in range(4)))
        k3 = f(tuple(s[i] + 0.5 * dt * k2[i] for i in range(4)))
        k4 = f(tuple(s[i] + dt * k3[i] for i in range(4)))
        x, y, vx, vy = (s[i] + dt / 6.0 * (k1[i] + 2 * k2[i] + 2 * k3[i] + k4[i]) for i in range(4))
        t += dt
    events.append(f"{fmt_t(t)} {diag}")
    return {
        "outcome": outcome, "success": outcome == "docked", "diagnostic": diag, "flight_time_s": round(t, 2),
        "final_range_m": round(math.hypot(x, y), 3), "final_speed_ms": round(math.hypot(vx, vy), 4),
        "rcs_fuel_remaining_t": round(fuel, 5), "events": events, "telemetry": trace,
    }

<!-- Source: https://mntnview-hack.durableintel.com/cookbooks/astrodynamics-workbench -->
<!-- Page title: J2000 Ephemeris, Azimuth Corridor & Lambert TOF Workbench · Systems of Intelligence -->

> Compute explicit launch_azimuth_deg and patched-conic tof_hours locally from GET /v1/catalog.

[← All Cookbooks](https://mntnview-hack.durableintel.com/cookbooks) How-To · Astrodynamics & Mission Design

# J2000 Ephemeris, Azimuth Corridor & Lambert TOF Workbench

Compute explicit launch_azimuth_deg and patched-conic tof_hours locally from GET /v1/catalog.

[Solving Earth Launch Azimuth & Plane-Change Penalty](#solving-earth-launch-azimuth-plane-change-penalty)[3D J2000 Keplerian Propagation from /v1/catalog](#3d-j2000-keplerian-propagation-from-v1-catalog) [Porkchop Sweep & Verification](#porkchop-sweep-verification)

Prerequisites

- Python 3.11+ standard library (`math`)
- Cached JSON response from `GET /v1/catalog`

## Solving Earth Launch Azimuth & Plane-Change Penalty

Achieved direct-ascent inclination satisfies `cos(inc_achieved) = cos(lat) * sin(az)`, with rotational assist `v_rot = 465.1 * cos(lat) * sin(az)` m/s. Clamp candidates inside `[min_azimuth_deg, max_azimuth_deg]` from your spaceport record in `/v1/catalog`.

ground_segment/astro.py · python

```python
import math

V_EQ_EARTH = 465.1  # m/s

def evaluate_earth_azimuth(
    lat_deg: float,
    min_az_deg: float,
    max_az_deg: float,
    target_inc_deg: float,
    target_v_orb_ms: float = 7668.0,
) -> tuple[float, float, float]:
    """Scan a spaceport corridor and return (best_az_deg, v_rot_ms, dv_plane_ms)."""
    lat = math.radians(lat_deg)
    best = None
    steps = max(1, int(round((max_az_deg - min_az_deg) * 4)))
    for i in range(steps + 1):
        az_deg = min_az_deg + (max_az_deg - min_az_deg) * (i / steps)
        sin_az = math.sin(math.radians(az_deg))
        cos_inc = max(-1.0, min(1.0, math.cos(lat) * sin_az))
        inc_achieved = math.degrees(math.acos(cos_inc))
        dv_plane = 2.0 * target_v_orb_ms * math.sin(math.radians(abs(inc_achieved - target_inc_deg)) / 2.0)
        v_rot = V_EQ_EARTH * math.cos(lat) * sin_az
        effective_cost = dv_plane - v_rot
        if best is None or effective_cost < best[0]:
            best = (effective_cost, az_deg, v_rot, dv_plane)
    assert best is not None
    return round(best[1], 3), round(best[2], 2), round(best[3], 2)
```

## 3D J2000 Keplerian Propagation from /v1/catalog

Every body and orbital node in `GET /v1/catalog` publishes semi-major axis, eccentricity, inclination, ascending node, argument of periapsis, epoch mean anomaly, and period. Propagate state vectors at `t_hours = tick * 8.64` to feed your Lambert solver.

ground_segment/kepler.py · python

```python
import math

def solve_kepler_e(mean_anom_rad: float, ecc: float, iters: int = 12) -> float:
    m = math.remainder(mean_anom_rad, math.tau)
    e_anom = m if ecc < 0.8 else math.pi
    for _ in range(iters):
        f = e_anom - ecc * math.sin(e_anom) - m
        fp = 1.0 - ecc * math.cos(e_anom)
        delta = f / fp
        e_anom -= delta
        if abs(delta) < 1e-12:
            break
    return e_anom

def kepler_position_km(elem: dict, tick: int) -> tuple[float, float, float]:
    """3D J2000 parent-frame position (km) matching /docs/physics."""
    t_hours = tick * 8.64
    a = elem["semi_major_axis_km"]
    ecc = elem["eccentricity"]
    period_h = elem["orbital_period_hours"]
    m0 = math.radians(elem["mean_anomaly_epoch_deg"])
    m = m0 + math.tau * (t_hours / period_h)
    e_anom = solve_kepler_e(m, ecc)

    x_p = a * (math.cos(e_anom) - ecc)
    y_p = a * math.sqrt(max(0.0, 1.0 - ecc * ecc)) * math.sin(e_anom)

    inc = math.radians(elem["inclination_deg"])
    raan = math.radians(elem["lon_asc_node_deg"])
    argp = math.radians(elem["arg_periapsis_deg"])

    cO, sO = math.cos(raan), math.sin(raan)
    cw, sw = math.cos(argp), math.sin(argp)
    ci, si = math.cos(inc), math.sin(inc)

    x = (cO * cw - sO * sw * ci) * x_p + (-cO * sw - sO * cw * ci) * y_p
    y = (sO * cw + cO * sw * ci) * x_p + (-sO * sw + cO * cw * ci) * y_p
    z = (sw * si) * x_p + (cw * si) * y_p
    return (x, y, z)
```

## Porkchop Sweep & Verification

Pair `kepler_position_km` with an Izzo or universal-variable Lambert solver to sweep `(depart_tick, tof_hours)` pairs and verify Oberth ejection and capture margins (`dv_oberth = sqrt(v_inf^2 + v_esc^2) - v_circ`). Run the corridor check below to confirm your azimuth math matches Cape Canaveral launching into `leo_return` (51.64°).

verify_astro.sh · bash

```bash
python3 -c "from ground_segment.astro import evaluate_earth_azimuth; print(evaluate_earth_azimuth(28.57, 35.0, 120.0, 51.64))"
```

expected output

```
(45.0, 288.83, 3.95)
```

> **Note**
>
> Space Race runs no server-side trajectory solvers. Cache /v1/catalog once at boot and solve launch azimuths and Lambert windows locally.
>
> More Cookbooks [16-Tick WebSocket Ingestor & SQLite Store →](https://mntnview-hack.durableintel.com/cookbooks/stream-ingestor)[Local 0.5 s RK4 Physics Twin & Pre-Flight HITL Pipeline →](https://mntnview-hack.durableintel.com/cookbooks/local-rk4-hitl-pipeline)[Hybrid Swarm: 1 s Control Plane + Claude Fable 5.2 + Durable API →](https://mntnview-hack.durableintel.com/cookbooks/hybrid-swarm-architecture)[Off-Earth step_site() FDIR, Thermal & Cryo Survival →](https://mntnview-hack.durableintel.com/cookbooks/site-autonomy-fdir)[Deploying to Azure Container Apps →](https://mntnview-hack.durableintel.com/cookbooks/azure-deployment-runbook)

<!-- Source: https://mntnview-hack.durableintel.com/cookbooks/site-autonomy-fdir -->
<!-- Page title: Off-Earth step_site() FDIR, Thermal & Cryo Survival · Systems of Intelligence -->

> Keep lunar, Martian, and orbital assets alive through 14-day nights, CME storms, 395 K thermal limits, and LH2 boiloff.

[← All Cookbooks](https://mntnview-hack.durableintel.com/cookbooks) How-To · Off-Earth Edge Autonomy

# Off-Earth step_site() FDIR, Thermal & Cryo Survival

Keep lunar, Martian, and orbital assets alive through 14-day nights, CME storms, 395 K thermal limits, and LH2 boiloff.

[Survival Priority Order Inside step_site(telem, mem)](#survival-priority-order-inside-stepsite-telem-mem)[Deterministic FDIR Controller Template](#deterministic-fdir-controller-template) [Verify It Works](#verify-it-works)

Prerequisites

- Python 3.11+ with `httpx` (`pip install httpx`)
- `tools/lint_vm.py` from the [Local RK4 & HITL Cookbook](https://mntnview-hack.durableintel.com/cookbooks/local-rk4-hitl-pipeline)
- Environment variables `SPACERACE_API_URL` and `SPACERACE_API_TOKEN`

## Survival Priority Order Inside step_site(telem, mem)

Off-Earth sites lose health fastest from four faults: radiation latch-up (`sel_latched`), thermal runaway (above 395 K, -28% health per tick), bus freeze (below 218 K), and cryogenic overpressure (above 285 kPa). Evaluate reflexes in strict priority order before setting industrial duty cycle:

- 1\. Radiation latch-up: if `sel_latched` is `True`, return `avionics_power_cycle = True` and `duty_cycle = 0.0` immediately; if `edac_seu_count > 0`, enable `edac_scrub = True`.
- 2\. Debris conjunction: if `collision_risk_pct > 1.2`, set `evade_conjunction = True`.
- 3\. Thermal envelope: hold `bus_temp_k` inside 245 K to 335 K (avoiding cold battery derate below 238 K and compute derate above 335 K).
- 4\. Cryogenic ullage: run `cryocooler_kw` when `lox`, `lh2`, or `lch4` ullage exceeds 225 kPa, accounting for 1.15x waste heat rejected into the bus radiator.

## Deterministic FDIR Controller Template

This Python-subset controller stays well within the 2,400 ops/tick budget and handles all seven HITL autonomy scenarios while leaving space for site-specific drilling or refining logic.

flight_sw/site_fdir_v1.py · python

```python
def step_site(telem, mem):
    cmd = {
        "enabled": True,
        "duty_cycle": 1.0,
        "heater_kw": 0.0,
        "cryocooler_kw": 0.0,
        "coolant_loop": "dual",
        "edac_scrub": telem["edac_seu_count"] > 0,
        "auto_repair": telem["health"] < 0.92 and telem["repair_parts_needed_t"] > 0.0,
    }

    # 1. Clear radiation latch-up immediately
    if telem["sel_latched"]:
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        return cmd

    # 2. Evade orbital debris conjunctions
    if telem["collision_risk_pct"] > 1.2:
        cmd["evade_conjunction"] = True

    # 3. Shed load during active flares, incoming CMEs (cme_eta_ticks is -1.0 when none), or low battery
    batt = telem["battery_pct"]
    cme_eta = telem["cme_eta_ticks"]
    flare = telem["flare_active"] or (cme_eta >= 0.0 and cme_eta <= 2.0)
    if flare:
        cmd["duty_cycle"] = 0.15
    elif batt < 0.25:
        cmd["duty_cycle"] = 0.10
    elif batt < 0.45 and telem["solar_flux"] < 0.1:
        cmd["duty_cycle"] = 0.35

    # 4. Maintain 245..335 K thermal envelope (freeze < 218 K, runaway > 395 K)
    t_bus = telem["bus_temp_k"]
    if t_bus < 248.0:
        cmd["heater_kw"] = clamp((252.0 - t_bus) * 3.5, 5.0, 90.0)
        cmd["coolant_loop"] = "stowed"
    elif t_bus > 332.0:
        cmd["duty_cycle"] = min(cmd["duty_cycle"], 0.45 if t_bus < 360.0 else 0.0)
        cmd["coolant_loop"] = "dual"

    # 5. Active ZBO cryocooling before 285 kPa relief venting
    max_ullage = max(telem["lox_ullage_kpa"], telem["lh2_ullage_kpa"], telem["lch4_ullage_kpa"])
    if max_ullage > 225.0 and batt > 0.30 and t_bus < 340.0:
        cmd["cryocooler_kw"] = clamp((max_ullage - 220.0) * 1.4, 8.0, 95.0)

    # 6. Clear lunar/Martian dust and auger glaze when power is healthy
    if telem["solar_dust_coat"] > 0.12 and batt > 0.50:
        cmd["eds_dust_sweep_kw"] = 12.0
    if telem["auger_glaze_mm"] > 0.8 and batt > 0.50:
        cmd["bakeout_kw"] = 20.0
        cmd["drill_rpm"] = -40.0

    return cmd
```

## Verify It Works

Lint the controller first, then run the high-risk hazard scenarios against `POST /v1/company/test-stand/autonomy` ($750 per run).

qualify_site.sh · bash

```bash
python3 tools/lint_vm.py flight_sw/site_fdir_v1.py step_site

for SCENARIO in lunar_night cme_storm cryo_boiloff high_heat; do
  python3 - "$SCENARIO" <<'PY'
import os, sys, httpx
src = open("flight_sw/site_fdir_v1.py").read()
r = httpx.post(
    f"{os.environ['SPACERACE_API_URL']}/v1/company/test-stand/autonomy",
    headers={"Authorization": f"Bearer {os.environ['SPACERACE_API_TOKEN']}"},
    json={"scenario": sys.argv[1], "ticks": 72, "code": src},
    timeout=30.0,
)
print(sys.argv[1], r.status_code, r.json().get("outcome"), r.json().get("min_health"))
PY
done
```

expected output

```
OK: flight_sw/site_fdir_v1.py passes Space Race Python-subset VM checks
lunar_night 200 survived 0.98
cme_storm 200 survived 0.96
cryo_boiloff 200 survived 0.99
high_heat 200 survived 0.97
```

> **Note**
>
> Off-Earth industrial assets execute step_site(telem, mem) locally with no light lag. A VmError or unhandled sel_latched freezes actuators at full draw.
>
> More Cookbooks [16-Tick WebSocket Ingestor & SQLite Store →](https://mntnview-hack.durableintel.com/cookbooks/stream-ingestor)[J2000 Ephemeris, Azimuth Corridor & Lambert TOF Workbench →](https://mntnview-hack.durableintel.com/cookbooks/astrodynamics-workbench)[Local 0.5 s RK4 Physics Twin & Pre-Flight HITL Pipeline →](https://mntnview-hack.durableintel.com/cookbooks/local-rk4-hitl-pipeline)[Hybrid Swarm: 1 s Control Plane + Claude Fable 5.2 + Durable API →](https://mntnview-hack.durableintel.com/cookbooks/hybrid-swarm-architecture)[Deploying to Azure Container Apps →](https://mntnview-hack.durableintel.com/cookbooks/azure-deployment-runbook)

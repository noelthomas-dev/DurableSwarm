"""Metered stateless HITL qualification stands (docs_flight-vm §4).

POST /v1/company/test-stand/flight   $2,000 per completed run
POST /v1/company/test-stand/autonomy $750 per completed run
Shared per-company Semaphore(2) and 16 runs / 10 ticks quota (429 + retry_after_ticks), 402 if cash < fee.

Billing/refund table (implemented exactly):
| outcome | HTTP | charged | quota |
| invalid body / range / azimuth corridor | 400 bad_request | $0 | no |
| unknown program_id / booster_program_id | 400 unknown_program | $0 | no |
| booster_landing without script or booster_script | 400 missing_program | $0 | no |
| flight script compile error | 400 compile_error | $0 | no |
| autonomy compile error / unknown scenario | 400 bad_request | $0 | refunded |
| cash / rate / concurrency | 402 / 429 | $0 | no |
| worker timeout | 503 | $0 | refunded |
| completed run (any outcome incl. script_error / vm_error) | 200 | fee | yes |
"""

from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, Body, Depends

from ...engine.metering import AUTONOMY_STAND_FEE, FLIGHT_STAND_FEE, QuotaError, hitl_admit
from ...engine.state import Company
from ...engine.world import World
from ...models.requests import AUTONOMY_SCENARIOS, AutonomyStandRequest, FlightStandRequest
from ...models.responses import AutonomyStandResponse, FlightStandResponse
from ..deps import get_world, require_company
from ..errors import ApiError

router = APIRouter(prefix="/v1/company/test-stand", tags=["HITL Test Stands ($)"])
STAND_TIMEOUT_S = 90.0


def _compile(source: str, entry: str, field: str, error: str = "compile_error"):
    from ...vm import CompileError, compile_program
    try:
        return compile_program(source, entry, field=field)
    except CompileError as e:
        raise ApiError(400, {"error": error, "message": str(e), "field": field, "line": getattr(e, "line", None)})


def _program(co: Company, ref: str, field: str):
    from ...engine.actions.software import find_program
    from ...engine.world import ActionError
    try:
        return find_program(co.flight_programs, ref).compiled
    except ActionError:
        raise ApiError(400, {"error": "unknown_program", "message": f"unknown {field} '{ref}'", "field": field})


async def _run_metered(world: World, co: Company, fee: float, fn, *args, **kwargs) -> dict:
    try:
        hitl_admit(world, co, fee)
    except QuotaError as e:
        raise ApiError(e.status, e.body, e.headers)
    co.hitl_inflight += 1
    co.hitl_runs.append(world.tick)
    t0 = time.perf_counter()
    try:
        res = await asyncio.wait_for(asyncio.to_thread(fn, *args, **kwargs), timeout=STAND_TIMEOUT_S)
    except asyncio.TimeoutError:
        co.hitl_runs.pop()
        raise ApiError(503, {"error": "worker_timeout", "message": "HITL worker timeout ($0, quota refunded)",
                             "retry_after_seconds": 5})
    except Exception as e:
        co.hitl_runs.pop()
        raise ApiError(503, {"error": "worker_unavailable", "message": f"HITL worker failed ($0, quota refunded): {e}"})
    finally:
        co.hitl_inflight -= 1
        world.metrics["hitl_durations_ms"].append((time.perf_counter() - t0) * 1000.0)
    charge = min(fee, co.cash)
    co.cash -= charge
    co.hitl_fees_paid_usd += charge
    res = dict(res)
    res["fee_charged_usd"] = fee
    res["cash_after_usd"] = round(co.cash, 2)
    return res


@router.post("/flight", response_model=FlightStandResponse, summary="Stateless 0.5 s RK4 flight qualification ($2,000/run)")
async def flight_stand(req: FlightStandRequest = Body(...), co: Company = Depends(require_company),
                       world: World = Depends(get_world)):
    """Never auto-retry on transport resets (a retry could double-charge)."""
    from ...physics.flight import run_flight
    from ...physics.launch_geometry import check_azimuth

    phase = getattr(req.phase, "value", req.phase)
    try:
        bp = world.blueprint(co, req.blueprint_id)
    except Exception:
        raise ApiError(400, {"error": "bad_request", "message": f"unknown blueprint '{req.blueprint_id}'", "field": "blueprint_id"})
    # programs ($0 failures, no quota)
    program = booster = None
    if req.script is not None:
        program = _compile(req.script, "step", "script")
    elif req.program_id is not None:
        program = _program(co, req.program_id, "program_id")
    if req.booster_script is not None:
        booster = _compile(req.booster_script, "step", "booster_script")
    elif req.booster_program_id is not None:
        booster = _program(co, req.booster_program_id, "booster_program_id")
    if program is None:
        if phase == "booster_landing" and booster is not None:
            program, booster = booster, None
        else:
            raise ApiError(400, {"error": "missing_program", "message": "supply script/program_id (or booster_script for booster_landing)"})
    # site
    body_node = req.body_node_id or "earth"
    spaceport = None
    body_id = "earth"
    terrain = None
    if req.spaceport_id or body_node == "earth" or body_node in world.spaceports:
        sid = req.spaceport_id or (co.home_spaceport_id if body_node == "earth" else body_node)
        spaceport = world.spaceports.get(sid)
        if spaceport is None:
            raise ApiError(400, {"error": "bad_request", "message": f"unknown spaceport '{sid}'", "field": "spaceport_id"})
    else:
        node = world.node(body_node)
        if node is None:
            raise ApiError(400, {"error": "bad_request", "message": f"unknown body_node_id '{body_node}'", "field": "body_node_id"})
        body_id = node.get("body_id") or "moon"
        terrain = {"terrain_slope_deg": node.get("terrain_slope_deg", 6.0), "boulder_hazard": node.get("boulder_hazard", 0.1)}
    az = req.launch_azimuth_deg
    if spaceport is not None and phase == "ascent":
        if az is None:
            az = 0.5 * (spaceport["min_azimuth_deg"] + spaceport["max_azimuth_deg"])  # INVENTED default
        if not check_azimuth(spaceport, az):
            raise ApiError(400, {"error": "bad_request", "field": "launch_azimuth_deg",
                                 "message": f"launch_azimuth_deg {az} outside [{spaceport['min_azimuth_deg']}, {spaceport['max_azimuth_deg']}]"})
    shear = req.wind_shear_ms
    if shear is None and spaceport is not None:
        shear = float(world.weather.get(spaceport["id"], {}).get("wind_shear_ms", 0.0))
    payload = min(5000.0, float(req.payload_mass_t or 0.0))
    kwargs = dict(program=program, booster_program=booster, body_id=body_id, spaceport=spaceport,
                  launch_azimuth_deg=az, wind_shear_ms=shear or 0.0, payload_mass_t=payload,
                  fuel_fraction=req.fuel_fraction,
                  dispersion_seed=req.dispersion_seed, entry_speed_ms=req.entry_speed_ms, entry_fpa_deg=req.entry_fpa_deg,
                  terrain=terrain)
    res = await _run_metered(world, co, FLIGHT_STAND_FEE, run_flight, phase, bp, **kwargs)
    stand = res.get("stand_outcome") or res.get("outcome")
    res["flight_outcome"] = res.get("outcome")
    res["outcome"] = stand
    res["blueprint_id"] = bp["blueprint_id"]
    res["launch_azimuth_deg"] = az
    return res


@router.post("/autonomy", response_model=AutonomyStandResponse, summary="Stateless step_site autonomy qualification ($750/run)")
async def autonomy_stand(req: AutonomyStandRequest = Body(...), co: Company = Depends(require_company),
                         world: World = Depends(get_world)):
    from ...physics.site_scenarios import run_autonomy
    if req.scenario not in AUTONOMY_SCENARIOS:
        raise ApiError(400, {"error": "bad_request", "message": f"unknown scenario '{req.scenario}'",
                             "field": "scenario", "valid": list(AUTONOMY_SCENARIOS)})
    if req.code is not None:
        program = _compile(req.code, "step_site", "code", error="bad_request")
    elif req.program_id is not None:
        from ...engine.actions.software import find_program
        from ...engine.world import ActionError
        try:
            program = find_program(co.site_programs, req.program_id).compiled
        except ActionError:
            raise ApiError(400, {"error": "unknown_program", "message": f"unknown program_id '{req.program_id}'"})
    else:
        raise ApiError(400, {"error": "bad_request", "message": "supply code (or program_id)"})
    ticks = max(1, min(72, int(req.ticks)))
    return await _run_metered(world, co, AUTONOMY_STAND_FEE, run_autonomy, program, req.scenario, ticks, req.seed)

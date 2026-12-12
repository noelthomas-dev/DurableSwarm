"""Broadcast & admin plane (docs_protocol §1.3). Team tokens (sr-...) get 403.

Admin (ADMIN_TOKEN) only — INVENTED practice controls:
  GET  /v1/admin/status            clock + world summary
  POST /v1/admin/pause | /resume   stop / start the wall-clock tick loop
  POST /v1/admin/speed             {tick_ms} or {sim_speed}; real game = 1000 ms
  POST /v1/admin/step              {ticks} advance N ticks immediately (works while paused)
  POST /v1/admin/reset             new stream_epoch, fresh world; existing team tokens are re-registered
  POST /v1/admin/rfp               force-generate one RFP
  POST /v1/admin/lock-registration {locked}
  GET  /v1/admin/companies         all companies incl. tokens (practice only)
Admin or Stage Pass (sr-watch-...):
  GET /v1/spectator/snapshot, GET /v1/broadcast/state, WS /ws/broadcast, WS /ws/spectator
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, Body, Depends, Request, WebSocket
from fastapi.responses import JSONResponse

from ...engine.rfp_generator import maybe_generate
from ...engine.views import leaderboard, nev
from ...engine.world import World
from ...models.requests import AdminSpeedRequest, AdminStepRequest
from ..deps import get_world, require_admin, require_broadcast

router = APIRouter(tags=["Admin & Broadcast plane"])


def _status(request: Request) -> dict:
    world: World = request.app.state.world
    loop = request.app.state.loop
    return {"tick": world.tick, "paused": world.paused, "tick_ms": loop.tick_ms, "sim_speed": round(1000.0 / loop.tick_ms, 4),
            "stream_epoch": world.epoch, "companies": len(world.companies), "registration_locked": world.registration_locked,
            "bots": [c.company_id for c in world.companies.values() if c.is_bot]}


@router.get("/v1/admin/status")
async def admin_status(request: Request, _=Depends(require_admin)):
    return _status(request)


@router.post("/v1/admin/pause")
async def admin_pause(request: Request, _=Depends(require_admin)):
    request.app.state.loop.pause()
    return _status(request)


@router.post("/v1/admin/resume")
async def admin_resume(request: Request, _=Depends(require_admin)):
    request.app.state.loop.resume()
    return _status(request)


@router.post("/v1/admin/speed")
async def admin_speed(request: Request, body: AdminSpeedRequest = Body(...), _=Depends(require_admin)):
    """`{"tick_ms": 250}` or `{"sim_speed": 4}` (4x faster than the real 1000 ms tick)."""
    if body.tick_ms is None and body.sim_speed is None:
        return JSONResponse({"error": "bad_request", "message": "give tick_ms or sim_speed"}, status_code=400)
    request.app.state.loop.set_speed(body.tick_ms, body.sim_speed)
    return _status(request)


@router.post("/v1/admin/step")
async def admin_step(request: Request, body: AdminStepRequest = Body(AdminStepRequest()), _=Depends(require_admin)):
    await request.app.state.loop.step(body.ticks)
    return _status(request)


@router.post("/v1/admin/reset")
async def admin_reset(request: Request, _=Depends(require_admin)):
    await request.app.state.reset_world()
    return _status(request)


@router.post("/v1/admin/rfp")
async def admin_rfp(world: World = Depends(get_world), _=Depends(require_admin)):
    return {"rfp": {k: v for k, v in (maybe_generate(world, force=True) or {}).items() if k != "bids"}}


@router.post("/v1/admin/lock-registration")
async def admin_lock(locked: bool = Body(True, embed=True), world: World = Depends(get_world), _=Depends(require_admin)):
    world.registration_locked = locked
    return {"registration_locked": locked}


@router.get("/v1/admin/companies")
async def admin_companies(world: World = Depends(get_world), _=Depends(require_admin)):
    return {"companies": [{"company_id": c.company_id, "name": c.name, "token": c.token, "is_bot": c.is_bot,
                           "home_spaceport_id": c.home_spaceport_id, "cash_usd": round(c.cash, 2),
                           "net_economic_value": nev(world, c)} for c in world.companies.values()]}


def spectator_snapshot(world: World) -> dict:
    return {"tick": world.tick, "paused": world.paused,
            "companies": [{"company_id": c.company_id, "name": c.name, "is_bot": c.is_bot, "home_spaceport_id": c.home_spaceport_id,
                           "assemblies": [{"assembly_id": a.assembly_id, "label": a.label, "node_id": a.node_id,
                                           "in_transit": a.in_transit, "status": a.status} for a in c.assemblies.values()]}
                          for c in world.companies.values()],
            "transits": [{"transit_id": t.transit_id, "company_id": t.company_id, "from_node": t.from_node, "to_node": t.to_node,
                          "arrival_tick": t.arrival_tick} for t in world.transits.values()],
            "recent_flights": list(world.flights)[-16:], "public_events": list(world.public_events)[-50:],
            "weather": world.weather, "leaderboard": leaderboard(world, None)["rankings"]}


@router.get("/v1/spectator/snapshot")
async def spectator(world: World = Depends(get_world), _=Depends(require_broadcast)):
    return spectator_snapshot(world)


@router.get("/v1/broadcast/{rest:path}")
async def broadcast(rest: str, world: World = Depends(get_world), _=Depends(require_broadcast)):
    return spectator_snapshot(world)


async def _broadcast_ws(ws: WebSocket):
    world: World = ws.app.state.world
    auth = ws.headers.get("authorization", "")
    tok = auth[7:].strip() if auth.lower().startswith("bearer ") else ws.query_params.get("token")
    ok = tok and (tok == world.settings.admin_token or tok == world.settings.stage_pass)
    if not ok:
        status = 403 if tok and tok.startswith("sr-") else 401
        try:
            await ws.send_denial_response(JSONResponse({"error": "forbidden" if status == 403 else "unauthorized"}, status_code=status))
        except Exception:
            await ws.close(code=4000 + status)
        return
    await ws.accept()
    last = -1
    try:
        while True:
            world = ws.app.state.world
            if world.tick != last:
                last = world.tick
                await ws.send_json(spectator_snapshot(world))
            await asyncio.sleep(0.2)
    except Exception:
        with contextlib.suppress(Exception):
            await ws.close()


@router.websocket("/ws/broadcast")
async def ws_broadcast(ws: WebSocket):
    await _broadcast_ws(ws)


@router.websocket("/ws/spectator")
async def ws_spectator(ws: WebSocket):
    await _broadcast_ws(ws)

"""Discovery, docs & public metadata ($0): /v1/health, /v1/event, /v1/register, /v1/catalog (+aliases),
/SKILL.md (+aliases), /docs/{protocol,actions,physics,flight-vm}, /v1/schema (+/v1/docs), /metrics,
/v1/gate/*, /sdk/*.

The ICD documents are served from the plain-text mirror in server_impl/data/docs/ (the real server
serves the original Markdown).
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from ...engine.world import STARTING_CASH, World
from ...models.requests import GateUnlockRequest, RegisterRequest
from ...models.responses import EventResponse, HealthResponse, RegisterResponse
from ...physics.constants import COMPANY_HISTORY_WINDOW_TICKS, SIM_HOURS_PER_TICK
from ..deps import get_world
from ..errors import ApiError

router = APIRouter(tags=["Discovery & Public"])
DOCS_DIR = Path(__file__).resolve().parents[2] / "data" / "docs"
DOC_FILES = {"skill": "docs_skill.txt", "protocol": "docs_protocol.txt", "actions": "docs_actions.txt",
             "physics": "docs_physics.txt", "flight-vm": "docs_flight-vm.txt"}


def read_doc(name: str) -> str:
    return (DOCS_DIR / DOC_FILES[name]).read_text()


def health_body(world: World, request: Request) -> dict:
    loop = request.app.state.loop
    return {"ok": True, "status": "ok", "world_id": world.settings.world_id, "tick": world.tick,
            "default_match_ticks": world.settings.match_ticks, "tick_ms": round(loop.tick_ms, 3),
            "sim_speed": round(1000.0 / loop.tick_ms, 4), "paused": world.paused,
            "registration_locked": world.registration_locked, "companies": len(world.companies),
            "stream_epoch": world.epoch, "sim_hours_per_tick": SIM_HOURS_PER_TICK}


@router.get("/v1/health", response_model=HealthResponse, summary="Wait-free server status")
async def health(request: Request, world: World = Depends(get_world)):
    """Public, $0. `{status, world_id, tick, default_match_ticks, tick_ms, paused, registration_locked, companies}`."""
    return health_body(world, request)


@router.get("/v1/event", response_model=EventResponse, summary="Match metadata")
async def event(request: Request, world: World = Depends(get_world)):
    """Public, $0. starting_cash, sim_hours_per_tick, retention_window_ticks, registration_mode, site_password_enabled."""
    s = world.settings
    return {"starting_cash": STARTING_CASH, "sim_hours_per_tick": SIM_HOURS_PER_TICK,
            "retention_window_ticks": COMPANY_HISTORY_WINDOW_TICKS,
            "registration_mode": "passcode" if s.event_passcode else "open",
            "site_password_enabled": bool(s.site_password), "world_id": s.world_id, "current_tick": world.tick,
            "default_match_ticks": s.match_ticks, "tick_ms": request.app.state.loop.tick_ms,
            "credit_line_usd": 1_000_000.0, "credit_line_post_orbit_usd": 2_500_000.0,
            "mock_server": True}


@router.post("/v1/register", response_model=RegisterResponse, summary="Enroll a company (event passcode)")
async def register(body: RegisterRequest, world: World = Depends(get_world)):
    """Public / passcode. Never retry blindly: every success mints a new company."""
    if world.registration_locked:
        raise ApiError(403, {"error": "registration_locked", "message": "Registration is locked for this match"})
    if world.settings.event_passcode and body.passcode != world.settings.event_passcode:
        raise ApiError(403, {"error": "invalid_passcode", "message": "Wrong or missing event passcode"})
    co = world.register_company(body.name, body.email or "", body.members)
    return {"company_id": co.company_id, "name": co.name, "members": co.members, "token": co.token,
            "home_spaceport_id": co.home_spaceport_id, "starting_cash": STARTING_CASH}


def _catalog(world: World) -> dict:
    cat = dict(world.catalog)
    cat["tick"] = world.tick
    return cat


@router.get("/v1/catalog", summary="Static solar-system catalog (cache once)")
async def catalog(world: World = Depends(get_world)):
    """Public, $0. 50 earth_spaceports, J2000 nodes & orbital_elements (no deposits/quirks), 27 modules,
    recipes/processes, economy, spot_prices_by_hub, macro_economy, space_catalog."""
    return _catalog(world)


@router.get("/v1/world", include_in_schema=False)
async def catalog_alias1(world: World = Depends(get_world)):
    return _catalog(world)


@router.get("/v1/public/catalog", include_in_schema=False)
async def catalog_alias2(world: World = Depends(get_world)):
    return _catalog(world)


def _md(text: str) -> PlainTextResponse:
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8")


@router.get("/SKILL.md", summary="Ground-Segment Architecture Skill", response_class=PlainTextResponse)
async def skill_md():
    return _md(read_doc("skill"))


@router.get("/skill.md", include_in_schema=False)
async def skill_md2():
    return _md(read_doc("skill"))


@router.get("/llms.txt", include_in_schema=False)
async def llms_txt():
    return _md(read_doc("skill"))


for _name in ("protocol", "actions", "physics", "flight-vm"):
    def _mk(n):
        async def handler():
            return _md(read_doc(n))
        handler.__name__ = f"doc_{n.replace('-', '_')}"
        return handler
    router.add_api_route(f"/docs/{_name}", _mk(_name), methods=["GET"], summary=f"ICD: /docs/{_name}",
                         response_class=PlainTextResponse)
    router.add_api_route(f"/docs/{_name}.md", _mk(_name), methods=["GET"], include_in_schema=False)


def consolidated_schema() -> dict:
    from pydantic import TypeAdapter

    from ... import vm
    from ...models import enums as E
    from ...models.actions import ACTION_DOMAINS, ACTION_KINDS, Action
    from ...models.packets import HelloFrame, StreamLaggedFrame, TypedStreamPacket

    enums = {}
    for name in ("Commodity", "ModuleKind", "FlightPhase", "PropellantType", "TransferMode", "ServiceKind",
                 "OrderSide", "LinkTier", "Clearance", "AutonomyScenario", "ConsortiumLegKind"):
        cls = getattr(E, name, None)
        if cls is not None:
            enums[name] = [m.value for m in cls]
    return {
        "title": "Space Race consolidated action & physics schema (practice mock)",
        "action_kinds": ACTION_KINDS, "action_domains": ACTION_DOMAINS,
        "actions": TypeAdapter(Action).json_schema(),
        "packets": TypeAdapter(TypedStreamPacket).json_schema(),
        "control_frames": {"hello": HelloFrame.model_json_schema(), "stream_lagged": StreamLaggedFrame.model_json_schema()},
        "enums": enums,
        "vm": {k: getattr(vm, k) for k in dir(vm) if k.isupper() and isinstance(getattr(vm, k), (int, float, str, list, tuple))},
    }


@router.get("/v1/schema", summary="Consolidated JSON schema (48 actions, enums, packets, VM)")
async def schema(request: Request):
    cache = getattr(request.app.state, "schema_cache", None)
    if cache is None:
        cache = request.app.state.schema_cache = consolidated_schema()
    return cache


@router.get("/v1/docs", include_in_schema=False)
async def schema_alias(request: Request):
    return await schema(request)


@router.get("/metrics", summary="Runtime tick & HITL latency metrics (JSON, or Prometheus with Accept: text/plain)")
async def metrics(request: Request, world: World = Depends(get_world)):
    loop = request.app.state.loop
    td = list(world.metrics["tick_durations_ms"])
    hd = list(world.metrics["hitl_durations_ms"])
    walls = loop.tick_walls[-61:]
    intervals = [b - a for a, b in zip(walls, walls[1:])]

    def stats(xs):
        if not xs:
            return {"count": 0}
        s = sorted(xs)
        return {"count": len(s), "mean": sum(s) / len(s), "p50": s[len(s) // 2], "p99": s[min(len(s) - 1, int(len(s) * 0.99))],
                "max": s[-1]}

    body = {"tick": world.tick, "tick_ms_target": loop.tick_ms, "paused": world.paused,
            "tick_compute_ms": stats(td), "hitl_ms": stats(hd),
            "tick_interval_ms": stats([x * 1000 for x in intervals]),
            "companies": len(world.companies), "ws_sockets": sum(c.ws_sockets for c in world.companies.values()),
            "uptime_s": round(time.time() - world.started_at, 1)}
    if "text/plain" in request.headers.get("accept", ""):
        lines = [f"spacerace_tick {world.tick}", f"spacerace_tick_ms_target {loop.tick_ms}",
                 f"spacerace_companies {len(world.companies)}", f"spacerace_ws_sockets {body['ws_sockets']}"]
        for k in ("tick_compute_ms", "hitl_ms", "tick_interval_ms"):
            for sk, sv in body[k].items():
                lines.append(f"spacerace_{k}_{sk} {sv}")
        return PlainTextResponse("\n".join(lines) + "\n")
    return body


@router.get("/v1/gate/status", tags=["Gate"], summary="Site password gate status")
async def gate_status(world: World = Depends(get_world)):
    return {"site_password_enabled": bool(world.settings.site_password)}


@router.post("/v1/gate/unlock", tags=["Gate"], summary="Unlock the site gate (sets sr_gate cookie)")
async def gate_unlock(body: GateUnlockRequest, world: World = Depends(get_world)):
    if not world.settings.site_password:
        return {"ok": True, "site_password_enabled": False}
    if body.password != world.settings.site_password:
        raise ApiError(401, {"error": "unauthorized", "message": "wrong site password"})
    resp = JSONResponse({"ok": True})
    resp.set_cookie("sr_gate", body.password, httponly=True, samesite="lax")
    return resp


QUICKSTART_SH = """#!/bin/sh
# Offline docs sync (practice mock). Usage: SPACERACE_API_URL=http://localhost:8100 sh quickstart.sh
set -e
URL="${SPACERACE_API_URL:-http://localhost:8100}"
mkdir -p spacerace-docs
curl -fsSL "$URL/SKILL.md" -o spacerace-docs/SKILL.md
curl -fsSL "$URL/docs/protocol" -o spacerace-docs/PROTOCOL_ICD.md
curl -fsSL "$URL/docs/actions" -o spacerace-docs/ACTIONS_REF.md
curl -fsSL "$URL/docs/physics" -o spacerace-docs/PHYSICS_SPEC.md
curl -fsSL "$URL/docs/flight-vm" -o spacerace-docs/FLIGHT_VM_SPEC.md
curl -fsSL "$URL/v1/openapi.json" -o spacerace-docs/openapi.json
curl -fsSL "$URL/v1/schema" -o spacerace-docs/schema.json
cat > spacerace-docs/.mcp.json <<EOF2
{"mcpServers": {"spacerace": {"type": "http", "url": "$URL/mcp", "headers": {"Authorization": "Bearer ${SPACERACE_API_TOKEN:-sr-YOUR-TEAM-TOKEN}"}}}}
EOF2
echo "Synced docs into ./spacerace-docs/"
"""


@router.get("/sdk/quickstart.sh", tags=["SDK"], response_class=PlainTextResponse, summary="Offline ICD sync script")
async def sdk_quickstart():
    return PlainTextResponse(QUICKSTART_SH, media_type="text/x-shellscript")

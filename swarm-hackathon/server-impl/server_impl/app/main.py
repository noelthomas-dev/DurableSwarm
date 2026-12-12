"""FastAPI application factory.

Run: `uvicorn server_impl.app.main:app --host 0.0.0.0 --port 8100`

* Swagger UI at /swagger, ReDoc at /redoc, OpenAPI 3.1 at /v1/openapi.json
  (the real server uses /docs/* for the ICD documents, so Swagger cannot live at /docs).
* Lifespan: builds the World, starts the TickLoop and the MCP session manager, spawns bots.
"""

from __future__ import annotations

import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from ..api import errors
from ..api.deps import extract_token
from ..api.routers import actions, admin, company, discovery, markets, p2p, stream, test_stands
from ..api.routers.mcp import mount_mcp
from ..config import Settings, load_settings
from ..engine.clock import TickLoop
from ..engine.world import World

log = logging.getLogger("server_impl")

DESCRIPTION = """
Practice reimplementation of the **Space Race** match server (Systems of Intelligence hackathon, 2026-12-12).
Built from the public docs mirror; values the docs do not give are **INVENTED** (see README).

* Auth: `Authorization: Bearer sr-...` (or `X-API-Key`, or `?token=`). Get a token from `POST /v1/register`
  (passcode from `EVENT_PASSCODE`, default `spacerace`).
* Clock: 1 tick = 1000 ms wall clock = 8.64 sim hours (change with `TICK_MS` / `SIM_SPEED` or `POST /v1/admin/speed`).
* Stream: `POST /v1/company/ws-ticket` then `WS /ws/company/stream?ticket=...&after_seq=N`.
* MCP: Streamable HTTP at `POST /mcp` (alias `/v1/mcp`).
* ICDs: `/SKILL.md`, `/docs/protocol`, `/docs/actions`, `/docs/physics`, `/docs/flight-vm`.
"""

TAGS = [
    {"name": "Discovery & Public", "description": "Docs, catalog, health, registration ($0)."},
    {"name": "Company & Streaming", "description": "whoami, ws-ticket, stream cursor, metered snapshots."},
    {"name": "Actions", "description": "POST /v1/company/actions — 48 action kinds, async at the next tick."},
    {"name": "HITL Test Stands ($)", "description": "Flight $2,000/run, autonomy $750/run."},
    {"name": "Markets, RFPs & Leaderboard", "description": "Macro curves, orderbooks, RFPs, NEV leaderboard, comms."},
    {"name": "P2P", "description": "Service listings and bilateral contracts."},
    {"name": "Admin & Broadcast plane", "description": "Admin token / Stage Pass only. Team tokens get 403."},
    {"name": "Gate", "description": "Site password gate."},
    {"name": "SDK", "description": "Helper downloads."},
]

GATE_BYPASS = ("/v1/health", "/metrics", "/v1/gate/")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.world = World(settings)
        app.state.loop = TickLoop(app.state.world)
        _spawn_bots(app)
        for name, tok in settings.dev_tokens:
            app.state.world.register_company(name, token=tok)
        async with app.state.mcp.session_manager.run():
            app.state.loop.start()
            try:
                yield
            finally:
                await app.state.loop.stop()

    app = FastAPI(title="Space Race match server (practice mock)", version="0.1.0", description=DESCRIPTION,
                  openapi_url="/v1/openapi.json", docs_url="/swagger", redoc_url="/redoc",
                  swagger_ui_oauth2_redirect_url="/swagger/oauth2-redirect", openapi_tags=TAGS,
                  lifespan=lifespan)
    app.state.settings = settings
    app.state.sockets = set()
    errors.install(app)
    app.add_middleware(GZipMiddleware, minimum_size=2048)

    @app.middleware("http")
    async def site_gate(request: Request, call_next):
        s = request.app.state.settings
        if s.site_password and not request.url.path.startswith(GATE_BYPASS):
            tok = extract_token(request)
            world = request.app.state.world
            ok = (tok and (world.company_by_token(tok) or tok in (s.admin_token, s.stage_pass))) or \
                request.cookies.get("sr_gate") == s.site_password or request.query_params.get("gate") == s.site_password
            if not ok:
                return JSONResponse({"error": "unauthorized", "message": "site password gate active (POST /v1/gate/unlock)"},
                                    status_code=401)
        return await call_next(request)

    for r in (discovery, company, stream, actions, test_stands, markets, p2p, admin):
        app.include_router(r.router)
    app.state.mcp = mount_mcp(app)

    async def reset_world():
        old: World = app.state.world
        app.state.loop.pause()
        await app.state.loop.stop()
        for ws in list(app.state.sockets):
            with contextlib.suppress(Exception):
                await ws.close(code=4000, reason="stream_epoch reset")
        new = World(settings)
        new.paused = False
        for co in old.companies.values():
            if not co.is_bot:
                new.register_company(co.name, co.email, co.members, token=co.token, home=co.home_spaceport_id)
        tick_ms = app.state.loop.tick_ms
        app.state.world = new
        app.state.loop = TickLoop(new)
        app.state.loop.tick_ms = tick_ms
        _spawn_bots(app)
        app.state.schema_cache = None
        app.state.loop.start()

    app.state.reset_world = reset_world
    return app


def _spawn_bots(app: FastAPI) -> None:
    world: World = app.state.world
    if not world.settings.bots:
        return
    try:
        from ..bots import spawn_all
        spawn_all(world, app.state.loop)
    except Exception:
        log.exception("bot spawn failed")


app = create_app()

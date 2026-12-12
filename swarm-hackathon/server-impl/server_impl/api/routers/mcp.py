"""Hosted Streamable HTTP MCP endpoint at POST /mcp (alias /v1/mcp), built on the official `mcp`
Python SDK (v2 `MCPServer`).

Docs: "14 MCP tools and 7 resources" + the `architect_ground_segment` prompt. Bearer sr-... required.
A development / inspection surface, not a live operations runtime.

Tools (14): read_docs, get_event_info, get_catalog, get_flight_computer_spec, get_company_whoami,
get_company_telemetry (DSN metered), poll_company_stream, submit_actions, run_flight_qualification ($2,000),
run_autonomy_qualification ($750), get_orderbook, get_rfps, get_p2p_market, get_leaderboard.
Resources (7): spacerace://docs/{skill,protocol,actions,physics,flight-vm}, spacerace://schema/openapi,
spacerace://schema/actions.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from ..errors import ApiError
from .discovery import DOC_FILES, read_doc

DOC_NAMES = list(DOC_FILES)


def build_mcp(app: FastAPI) -> MCPServer:
    mcp = MCPServer(name="spacerace", title="Space Race (practice mock)", version="0.1.0",
                    instructions=("Space Race hosted MCP: read ICDs, inspect the catalog and your company, run targeted "
                                  "qualification. Do not run live operations through MCP; build a ground segment."))

    def world():
        return app.state.world

    def company(ctx: Context):
        headers = ctx.headers or {}
        auth = headers.get("authorization", "")
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else headers.get("x-api-key")
        co = world().company_by_token(tok) if tok else None
        if co is None:
            raise ValueError("unauthorized: Bearer sr-... team token required")
        return co

    def _err(e: ApiError) -> dict:
        return {"http_status": e.status, **e.body}

    # ---------------------------------------------------------------- tools
    @mcp.tool(description="Fetch one of the five Markdown ICDs (skill, protocol, actions, physics, flight-vm) or "
                          "'openapi' / 'schema'. $0.")
    async def read_docs(doc: str = "skill") -> str:
        if doc in DOC_FILES:
            return read_doc(doc)
        if doc == "openapi":
            return json.dumps(app.openapi())
        if doc == "schema":
            from .discovery import consolidated_schema
            return json.dumps(consolidated_schema())
        return f"unknown doc '{doc}'; choose one of {DOC_NAMES + ['openapi', 'schema']}"

    @mcp.tool(description="Match length, tick speed, retention window and registration mode. $0.")
    async def get_event_info() -> dict:
        w = world()
        loop = app.state.loop
        return {"world_id": w.settings.world_id, "tick": w.tick, "tick_ms": loop.tick_ms, "paused": w.paused,
                "default_match_ticks": w.settings.match_ticks, "sim_hours_per_tick": 8.64, "retention_window_ticks": 16,
                "registration_mode": "passcode" if w.settings.event_passcode else "open", "starting_cash": 4_000_000.0}

    @mcp.tool(description="Read the static catalog: 50 spaceports, J2000 orbital elements, 27 modules, recipes, Earth prices. "
                          "Optional `section` (e.g. earth_spaceports, nodes, modules, commodities, recipes, economy). $0.")
    async def get_catalog(section: str | None = None) -> Any:
        cat = world().catalog
        if section:
            return {section: cat.get(section), "available_sections": sorted(cat)} if section in cat else {
                "error": f"unknown section '{section}'", "available_sections": sorted(cat)}
        return cat

    @mcp.tool(description="VM grammar, budgets, builtins, raw telem keys and actuator outputs, HITL stand limits. $0.")
    async def get_flight_computer_spec() -> str:
        return read_doc("flight-vm")

    @mcp.tool(description="company_id, cash, NEV, home spaceport with live weather, stream_latest_seq. $0.")
    async def get_company_whoami(ctx: Context) -> dict:
        from ...engine.views import whoami
        return whoami(world(), company(ctx))

    @mcp.tool(description="One-off compact (default) or full state snapshot. DSN METERED: 2 compact / 16 ticks, "
                          "1 full / 32 ticks free, then $150-$25,000.")
    async def get_company_telemetry(ctx: Context, compact: bool = True) -> dict:
        from ...engine.metering import QuotaError, charge_snapshot
        from ...engine.views import snapshot
        co = company(ctx)
        try:
            fee = charge_snapshot(world(), co, full=not compact)
        except QuotaError as e:
            return {"http_status": e.status, **e.body}
        return {**snapshot(world(), co, compact=compact), "dsn_fee_charged_usd": fee}

    @mcp.tool(description="Read a slice of the 16-tick stream ring (after_seq, limit<=200). $0.")
    async def poll_company_stream(ctx: Context, after_seq: int = 0, limit: int = 50) -> dict:
        co = company(ctx)
        w = world()
        return w.streams[co.company_id].page(after_seq, max(1, min(200, limit)), w.tick)

    @mcp.tool(description="Queue an idempotent test batch: {actions: [...], idempotency_key}. Same validation as "
                          "POST /v1/company/actions. $0.")
    async def submit_actions(ctx: Context, actions: list[dict], idempotency_key: str | None = None) -> dict:
        from pydantic import ValidationError

        from ...models.actions import ActionBatch
        from .actions import enqueue
        co = company(ctx)
        try:
            batch = ActionBatch.model_validate({"actions": actions, "idempotency_key": idempotency_key})
        except ValidationError as e:
            return {"http_status": 400, "error": "bad_request", "message": str(e)[:2000]}
        try:
            return enqueue(world(), co, batch)
        except ApiError as e:
            return _err(e)

    @mcp.tool(description="Run the stateless 0.5 s RK4 flight qualification stand. $2,000 per completed run. "
                          "Body fields as POST /v1/company/test-stand/flight (blueprint_id, phase, script, launch_azimuth_deg, ...).")
    async def run_flight_qualification(ctx: Context, request: dict) -> dict:
        from pydantic import ValidationError

        from ...models.requests import FlightStandRequest
        from .test_stands import flight_stand
        co = company(ctx)
        try:
            req = FlightStandRequest.model_validate(request)
            return await flight_stand(req, co, world())
        except ValidationError as e:
            return {"http_status": 400, "error": "bad_request", "message": str(e)[:2000]}
        except ApiError as e:
            return _err(e)

    @mcp.tool(description="Run step_site against a hazard scenario (lunar_night, cme_storm, cryo_boiloff, silica_glaze, "
                          "high_heat, kessler_debris, orbital_conjunction). $750 per completed run.")
    async def run_autonomy_qualification(ctx: Context, request: dict) -> dict:
        from pydantic import ValidationError

        from ...models.requests import AutonomyStandRequest
        from .test_stands import autonomy_stand
        co = company(ctx)
        try:
            req = AutonomyStandRequest.model_validate(request)
            return await autonomy_stand(req, co, world())
        except ValidationError as e:
            return {"http_status": 400, "error": "bad_request", "message": str(e)[:2000]}
        except ApiError as e:
            return _err(e)

    @mcp.tool(description="Resting P2P limit orders, recent fills and macro demand curves. $0.")
    async def get_orderbook(node_id: str | None = None, commodity: str | None = None) -> dict:
        from .markets import _orderbook, macro_body
        return {**_orderbook(world(), node_id, commodity), "macro": macro_body(world())}

    @mcp.tool(description="Open sealed-bid RFPs (with your my_bid), consortiums and public utility tariffs. $0.")
    async def get_rfps(ctx: Context) -> dict:
        from .markets import rfps
        return await rfps(company(ctx), world())

    @mcp.tool(description="Commercial service listings and your bilateral contracts. $0.")
    async def get_p2p_market(ctx: Context) -> dict:
        from .p2p import contracts, listings
        co = company(ctx)
        return {"listings": (await listings(None, None, co, world()))["listings"], "contracts": (await contracts(co, world()))["contracts"]}

    @mcp.tool(description="Live NEV rankings with your own unredacted cash, debt and revenue. $0.")
    async def get_leaderboard(ctx: Context) -> dict:
        from ...engine.views import leaderboard
        return leaderboard(world(), company(ctx))

    # ------------------------------------------------------------ resources
    for name in DOC_NAMES:
        def _mk(n):
            def res() -> str:
                return read_doc(n)
            res.__name__ = f"doc_{n.replace('-', '_')}"
            return res
        mcp.resource(f"spacerace://docs/{name}", name=f"{name}", title=f"ICD: {name}", mime_type="text/markdown")(_mk(name))

    @mcp.resource("spacerace://schema/openapi", name="openapi", title="OpenAPI 3.1 specification", mime_type="application/json")
    def openapi_res() -> str:
        return json.dumps(app.openapi())

    @mcp.resource("spacerace://schema/actions", name="schema", title="Consolidated action & physics JSON schema",
                  mime_type="application/json")
    def schema_res() -> str:
        from .discovery import consolidated_schema
        return json.dumps(consolidated_schema())

    # --------------------------------------------------------------- prompt
    @mcp.prompt(name="architect_ground_segment", description="Architecture prompt for building your team's ground segment.")
    def architect_ground_segment(language: str = "python", storage: str = "sqlite") -> str:
        return (f"Design a Space Race ground segment in {language} with {storage} storage. Build the five subsystems from "
                "/SKILL.md: (1) WebSocket stream ingestor keyed by (stream_epoch, seq) with ws-ticket minting, hello/epoch "
                "handling and stream_lagged HTTP backfill; (2) local J2000 Kepler + Lambert + azimuth workbench from "
                "/v1/catalog and a 0.5 s RK4 twin from /docs/physics; (3) versioned step()/step_site() programs with a local "
                "VM linter and dispersion sweeps before paying for HITL stands; (4) a deterministic 1 s control loop with "
                "deterministic idempotency keys; (5) an optional strategic agent layer that reads YOUR database. "
                "Read spacerace://docs/protocol and spacerace://docs/actions first.")

    return mcp


class MCPEndpoint:
    """ASGI endpoint for /mcp and /v1/mcp: Bearer check, then hand off to the SDK session manager."""

    def __init__(self, app: FastAPI, mcp: MCPServer):
        self.app = app
        self.mcp = mcp

    async def __call__(self, scope, receive, send):
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        auth = headers.get("authorization", "")
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else headers.get("x-api-key")
        if not tok or self.app.state.world.company_by_token(tok) is None:
            resp = JSONResponse({"error": "unauthorized", "message": "MCP requires Authorization: Bearer sr-..."}, status_code=401)
            await resp(scope, receive, send)
            return
        await self.mcp.session_manager.handle_request(scope, receive, send)


def mount_mcp(app: FastAPI) -> MCPServer:
    from starlette.routing import Route
    mcp = build_mcp(app)
    # creating the Starlette sub-app initialises the session manager; we route to it directly so that
    # POST /mcp works without a trailing-slash redirect.
    mcp.streamable_http_app(streamable_http_path="/mcp", json_response=False, stateless_http=False,
                            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
    endpoint = MCPEndpoint(app, mcp)
    for path in ("/mcp", "/v1/mcp"):
        app.router.routes.append(Route(path, endpoint=endpoint, methods=["GET", "POST", "DELETE"], include_in_schema=False))
    return mcp

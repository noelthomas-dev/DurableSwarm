"""FastAPI app: REST (spec s9) under /api (also reachable without the prefix), live push, built UI on /."""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .actions import ActionValidator
from .config import Settings, load_settings
from .engine import Engine
from .hub import Hub
from .models import CATEGORIES
from .providers import make_provider
from .store import Store

log = logging.getLogger("agent_ops.app")


class Decision(BaseModel):
    actor: str = Field(min_length=1, max_length=40)
    note: str = Field("", max_length=1000)
    confirm: str | None = None


class Ask(BaseModel):
    actor: str = Field(min_length=1, max_length=40)
    question: str = Field("", max_length=1000)


class IdeaIn(BaseModel):
    author: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=3, max_length=2000)
    category: str = "infra"


class NoteIn(BaseModel):
    sender: str = Field(alias="from", min_length=1, max_length=40)
    to: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=500)


class OrderIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    allowed_kinds: list[str]
    param_bounds: dict = Field(default_factory=dict)     # {"kind": {"field": [lo, hi]}}
    max_per_hour: int = Field(2, ge=0, le=60)
    note: str = ""
    created_by: str = Field(min_length=1, max_length=40)
    enabled: bool = True


class SpendIn(BaseModel):
    line: str
    usd: float = Field(ge=0, le=1000)
    note: str = ""
    actor: str = Field(min_length=1, max_length=40)


class HandsOffIn(BaseModel):
    enabled: bool
    actor: str = Field("api", min_length=1, max_length=40)


class AgentToggle(BaseModel):
    actor: str = Field(min_length=1, max_length=40)


def create_app(settings: Settings | None = None, *, engine: Engine | None = None) -> FastAPI:
    s = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if engine is None:
            store = Store(s.db_path)
            validator = await asyncio.to_thread(ActionValidator.load, s.server_url)
            app.state.engine = Engine(s, store, make_provider(s), validator=validator, hub=Hub())
        else:
            app.state.engine = engine
        await app.state.engine.start()
        log.info("agent-ops up: provider=%s concurrency=%s shadow=%s", s.provider, s.concurrency, s.shadow)
        if s.shadow:
            log.warning("SHADOW MODE: plans are never handed to the controller (logged instead); spend cap $%.2f",
                        s.shadow_max_usd)
        yield
        await app.state.engine.stop()

    app = FastAPI(title="agent-ops", version="0.1.0", lifespan=lifespan,
                  description="Space Race agent orchestration: monitors, coordinator, opportunity board, approvals.")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    r = APIRouter()

    def E(request: Request) -> Engine:
        return request.app.state.engine

    def guard(fn):
        try:
            return fn()
        except KeyError as exc:
            raise HTTPException(404, f"not found: {exc}") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    async def aguard(coro):
        try:
            return await coro
        except KeyError as exc:
            raise HTTPException(404, f"not found: {exc}") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @r.get("/health")
    def health(request: Request):
        e = E(request)
        return {"ok": True, "provider": e.s.provider, "shadow": e.s.shadow, "tick": e.tick, "mc_ok": e.mc_ok}

    @r.get("/status")
    def status(request: Request):
        return E(request).status()

    @r.get("/agents")
    def agents(request: Request):
        return E(request).agents_status()

    @r.post("/agents/{name}/run")
    def run_agent(name: str, body: AgentToggle, request: Request):
        guard(lambda: E(request).run_agent_now(name, body.actor))
        return {"ok": True}

    @r.post("/agents/{name}/{action}")
    def toggle_agent(name: str, action: str, body: AgentToggle, request: Request):
        e = E(request)
        if name not in e.s.agents or action not in ("enable", "disable"):
            raise HTTPException(404, "unknown agent or action")
        e.store.update("agent_state", "agent", name, {"enabled": int(action == "enable"),
                                                      "disabled_reason": None if action == "enable" else f"by {body.actor}"})
        e.store.approval(e.tick, body.actor, "agent", name, action, "")
        e.hub.publish("agents", {"agent": name})
        return {"ok": True}

    # ------------------------------------------------------------ cards
    @r.get("/cards")
    def cards(request: Request, status: str | None = None, category: str | None = None,
              include_closed: bool = False, limit: int = Query(200, le=1000)):
        e = E(request)
        sql, params = "SELECT * FROM cards WHERE 1=1", []
        if status:
            sts = status.split(",")
            sql += f" AND status IN ({','.join('?' * len(sts))})"
            params += sts
        elif not include_closed:
            sql += " AND status NOT IN ('invalid')"
        if category:
            sql += " AND category=?"
            params.append(category)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return {"tick": e.tick, "tick_ms": e.tick_ms, "cards": e.store.q(sql, params)}

    @r.get("/cards/{card_id}")
    def card(card_id: str, request: Request):
        c = E(request).store.card(card_id)
        if not c:
            raise HTTPException(404, "no such card")
        return c

    @r.post("/cards/{card_id}/approve")
    async def approve_card(card_id: str, body: Decision, request: Request):
        return await aguard(E(request).approve_card(card_id, body.actor, body.note, body.confirm))

    @r.post("/cards/{card_id}/reject")
    def reject_card(card_id: str, body: Decision, request: Request):
        return guard(lambda: E(request).reject_card(card_id, body.actor, body.note))

    @r.post("/cards/{card_id}/ask")
    def ask(card_id: str, body: Ask, request: Request):
        guard(lambda: E(request).ask_coordinator(card_id, body.actor, body.question))
        return {"ok": True}

    # ------------------------------------------------------------ plans + ideas
    @r.get("/plans")
    def plans(request: Request, status: str | None = None, limit: int = Query(100, le=500)):
        e = E(request)
        if status:
            sts = status.split(",")
            rows = e.store.q(f"SELECT * FROM plans WHERE status IN ({','.join('?' * len(sts))}) "
                             "ORDER BY created_at DESC LIMIT ?", (*sts, limit))
        else:
            rows = e.store.q("SELECT * FROM plans ORDER BY created_at DESC LIMIT ?", (limit,))
        return {"tick": e.tick, "plans": rows}

    @r.get("/plans/{plan_id}")
    def plan(plan_id: str, request: Request):
        e = E(request)
        p = e.store.plan(plan_id)
        if not p:
            raise HTTPException(404, "no such plan")
        p["approved_plan"] = e.store.one("SELECT * FROM approved_plans WHERE plan_id=?", (plan_id,))
        return p

    @r.post("/plans/{plan_id}/approve")
    async def approve_plan(plan_id: str, body: Decision, request: Request):
        return await aguard(E(request).approve_plan(plan_id, body.actor, note=body.note, confirm=body.confirm))

    @r.post("/plans/{plan_id}/reject")
    async def reject_plan(plan_id: str, body: Decision, request: Request):
        return await aguard(E(request).reject_plan(plan_id, body.actor, body.note))

    @r.get("/approved-plans")
    def approved_plans(request: Request):
        return E(request).store.q("SELECT * FROM approved_plans ORDER BY approved_at DESC LIMIT 200")

    @r.get("/ideas")
    def ideas(request: Request):
        return E(request).store.q("SELECT * FROM ideas ORDER BY created_at DESC LIMIT 200")

    @r.post("/ideas")
    def post_idea(body: IdeaIn, request: Request):
        if body.category not in CATEGORIES:
            raise HTTPException(422, f"category must be one of {CATEGORIES}")
        return E(request).submit_idea(body.author, body.text, body.category)

    # ------------------------------------------------------------ agent-to-agent notes
    @r.get("/notes")
    def notes(request: Request, limit: int = Query(50, ge=1, le=500)):
        return E(request).store.q("SELECT * FROM notes ORDER BY id DESC LIMIT ?", (limit,))

    @r.post("/notes")
    def post_note(body: NoteIn, request: Request):
        """Outside agents (flight engineer, launch director) talk to the roster; stored as from ext:<name>."""
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", body.sender.removeprefix("ext:").strip()) or "unknown"
        return guard(lambda: E(request).post_note(f"ext:{name}", body.to, body.text))

    # ------------------------------------------------------------ threads (runs) + ledger
    @r.get("/threads")
    def threads(request: Request, agent: str | None = None, status: str | None = None,
                limit: int = Query(100, le=500)):
        sql = ("SELECT run_id, agent, provider, model, would_model, trigger_kind, priority, status, tick, enqueued_at, "
               "started_at, finished_at, queue_wait_ms, latency_ms, inputs_summary, error, repaired, input_tokens, "
               "cached_tokens, output_tokens, usd, would_usd, result_json FROM runs WHERE 1=1")
        params: list = []
        if agent:
            sql += " AND agent=?"
            params.append(agent)
        if status:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY enqueued_at DESC LIMIT ?"
        params.append(limit)
        return E(request).store.q(sql, params)

    @r.get("/threads/{run_id}")
    def thread(run_id: str, request: Request):
        e = E(request)
        run = e.store.one("SELECT * FROM runs WHERE run_id=?", (run_id,))
        if not run:
            raise HTTPException(404, "no such run")
        run["calls"] = e.store.q("SELECT * FROM llm_calls WHERE run_id=? ORDER BY id", (run_id,))
        run["cards"] = e.store.q("SELECT card_id, title, status, category, urgency FROM cards WHERE run_id=?", (run_id,))
        run["plans"] = e.store.q("SELECT plan_id, title, status FROM plans WHERE run_id=?", (run_id,))
        return run

    @r.get("/ledger")
    def ledger(request: Request):
        return E(request).ledger()

    @r.post("/policy/hands_off")
    def set_hands_off(body: HandsOffIn, request: Request):
        """Kill switch for hands-off approvals: {"enabled": false} stops them at once (kept across restarts)."""
        return E(request).set_hands_off(body.enabled, body.actor)

    @r.post("/budget/manual")
    def manual_spend(body: SpendIn, request: Request):
        e = E(request)
        if body.line not in e.s.budget.get("lines", {}):
            raise HTTPException(422, "unknown budget line")
        e.store.insert("manual_spend", {"ts": time.time(), "line": body.line, "usd": body.usd, "note": body.note,
                                        "actor": body.actor})
        e.hub.publish("ledger", {})
        return {"ok": True}

    # ------------------------------------------------------------ approvals, standing orders, events
    @r.get("/approvals")
    def approvals(request: Request, limit: int = Query(200, le=1000)):
        return E(request).store.q("SELECT * FROM approvals ORDER BY id DESC LIMIT ?", (limit,))

    @r.get("/standing-orders")
    def standing_orders(request: Request):
        e = E(request)
        rows = e.store.q("SELECT * FROM standing_orders ORDER BY created_at DESC")
        for o in rows:
            o["uses"] = e.store.q("SELECT plan_id, ts FROM standing_order_uses WHERE order_id=? ORDER BY ts DESC",
                                  (o["order_id"],))
        return rows

    @r.post("/standing-orders")
    def post_order(body: OrderIn, request: Request):
        e = E(request)
        bad = [k for k in body.allowed_kinds if k not in e.validator.kinds]
        if bad:
            raise HTTPException(422, f"unknown action kinds {bad}")
        oid = "so-" + uuid.uuid4().hex[:6]
        e.store.insert("standing_orders", {"order_id": oid, "name": body.name, "enabled": int(body.enabled),
                                           "allowed_kinds_json": body.allowed_kinds,
                                           "param_bounds_json": body.param_bounds, "max_per_hour": body.max_per_hour,
                                           "note": body.note, "created_by": body.created_by, "created_at": time.time()})
        e.store.approval(e.tick, body.created_by, "standing_order", oid, "create", body.name)
        e.hub.publish("approvals", {})
        return e.store.one("SELECT * FROM standing_orders WHERE order_id=?", (oid,))

    @r.post("/standing-orders/{order_id}/{action}")
    def toggle_order(order_id: str, action: str, body: AgentToggle, request: Request):
        e = E(request)
        if action not in ("enable", "disable"):
            raise HTTPException(404, "unknown action")
        if not e.store.update("standing_orders", "order_id", order_id, {"enabled": int(action == "enable")}):
            raise HTTPException(404, "no such order")
        e.store.approval(e.tick, body.actor, "standing_order", order_id, action, "")
        e.hub.publish("approvals", {})
        return {"ok": True}

    @r.get("/events")
    def events(request: Request, limit: int = Query(100, le=500)):
        return E(request).store.q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))

    @r.get("/schema/actions")
    def action_kinds(request: Request):
        e = E(request)
        return {"source": e.validator.source, "kinds": e.validator.kinds, "domains": e.validator.domains}

    # ------------------------------------------------------------ live push
    @r.websocket("/live")
    async def live(ws: WebSocket):
        await ws.accept()
        hub: Hub = ws.app.state.engine.hub
        q = hub.subscribe()
        try:
            await ws.send_text('{"topic":"hello","data":null}')
            while True:
                await ws.send_text(await q.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            hub.unsubscribe(q)

    @r.get("/live/sse")
    async def live_sse(request: Request):
        hub: Hub = request.app.state.engine.hub
        q = hub.subscribe()

        async def gen():
            try:
                yield 'data: {"topic":"hello","data":null}\n\n'
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {msg}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                hub.unsubscribe(q)
        return StreamingResponse(gen(), media_type="text/event-stream")

    app.include_router(r, prefix="/api")
    app.include_router(r, include_in_schema=False)   # spec s9 paths without the prefix (GET /cards, ...)

    static = Path(s.static_dir)
    if static.is_dir() and (static / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(static / "index.html")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            f = static / path
            if f.is_file():
                return FileResponse(f)
            return FileResponse(static / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        def root():
            return JSONResponse({"service": "agent-ops", "ui": "not built; run `make ui` or use the Vite dev server on :8301"})
    return app

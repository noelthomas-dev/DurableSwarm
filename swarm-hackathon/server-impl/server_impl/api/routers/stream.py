"""Company stream: HTTP cursor recovery (GET /v1/company/stream) and the WebSocket
data plane (WS /ws/company/stream?ticket=wst-...&after_seq=N).

WebSocket contract (docs_protocol §4):
1. Ticket is single-use and expires after 60 s (401 otherwise). A Bearer token / ?token= is also accepted.
2. Max 32 concurrent sockets per company (429 otherwise).
3. First frame is `hello` (no seq). Then retained packets with seq > after_seq are replayed
   (omit after_seq for zero replay), then live packets every tick.
4. A slow consumer whose queue overflows gets a `stream_lagged` frame and must backfill via HTTP.
"""

from __future__ import annotations

import asyncio
import contextlib
import time

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from ...engine.state import Company
from ...engine.world import World
from ...models.responses import StreamPage
from ..deps import get_world, require_company

router = APIRouter(tags=["Company & Streaming"])
MAX_SOCKETS = 32


@router.get("/v1/company/stream", response_model=StreamPage, summary="HTTP cursor gap recovery over the 16-tick ring ($0)")
async def stream_page(after_seq: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=1000),
                co: Company = Depends(require_company), world: World = Depends(get_world)):
    """Loop while `has_more` is true; dedupe by (stream_epoch, seq)."""
    return world.streams[co.company_id].page(after_seq, limit, world.tick)


async def _deny(ws: WebSocket, status: int, body: dict) -> None:
    try:
        await ws.send_denial_response(JSONResponse(body, status_code=status))
    except Exception:
        with contextlib.suppress(Exception):
            await ws.close(code=4000 + status, reason=body.get("error", ""))


@router.websocket("/ws/company/stream")
async def ws_stream(ws: WebSocket, ticket: str | None = None, after_seq: int | None = None, token: str | None = None):
    world: World = ws.app.state.world
    co = None
    if ticket:
        entry = world.tickets.pop(ticket, None)
        if entry and entry[1] >= time.time():
            co = world.companies.get(entry[0])
        if co is None:
            await _deny(ws, 401, {"error": "unauthorized", "message": "invalid, used or expired ws ticket"})
            return
    else:
        auth = ws.headers.get("authorization", "")
        tok = auth[7:].strip() if auth.lower().startswith("bearer ") else (ws.headers.get("x-api-key") or token)
        co = world.company_by_token(tok) if tok else None
        if co is None:
            await _deny(ws, 401, {"error": "unauthorized", "message": "mint a ticket via POST /v1/company/ws-ticket"})
            return
    if co.ws_sockets >= MAX_SOCKETS:
        await _deny(ws, 429, {"error": "too_many_sockets", "message": "max 32 concurrent sockets per company",
                              "retry_after_seconds": 1})
        return
    await ws.accept()
    co.ws_sockets += 1
    sockets = ws.app.state.sockets
    sockets.add(ws)
    stream = world.streams[co.company_id]
    sub = stream.subscribe()
    try:
        await ws.send_json(stream.hello(world.tick, co.home_spaceport_id, after_seq))
        last = stream.latest_seq if after_seq is None else after_seq
        for p in stream.after(last):
            await ws.send_json(p)
            last = p["seq"]

        async def reader():
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    return

        rtask = asyncio.create_task(reader())
        try:
            while not rtask.done():
                if sub.skipped:
                    skipped, sub.skipped = sub.skipped, 0
                    # drain whatever is buffered; the client must backfill via HTTP
                    while not sub.queue.empty():
                        sub.queue.get_nowait()
                        skipped += 1
                    await ws.send_json(stream.lagged_frame(skipped))
                    last = stream.latest_seq
                    continue
                get = asyncio.create_task(sub.queue.get())
                done, _ = await asyncio.wait({get, rtask}, timeout=15.0, return_when=asyncio.FIRST_COMPLETED)
                if get not in done:
                    get.cancel()
                    continue
                p = get.result()
                if p["seq"] <= last:
                    continue
                await ws.send_json(p)
                last = p["seq"]
        finally:
            rtask.cancel()
    except (WebSocketDisconnect, RuntimeError, ConnectionError):
        pass
    finally:
        stream.unsubscribe(sub)
        co.ws_sockets = max(0, co.ws_sockets - 1)
        sockets.discard(ws)
        with contextlib.suppress(Exception):
            await ws.close()

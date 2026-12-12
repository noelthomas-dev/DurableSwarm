"""Company plane (Bearer sr-...): whoami ($0), ws-ticket ($0), events ($0), and the DSN-metered
cold-recovery snapshots /v1/company/telemetry (2 compact free / 16 ticks) and /v1/company/state
(= ?compact=0, 1 full free / 32 ticks). Snapshots never include ephemeral stream history."""

from __future__ import annotations

import secrets
import time

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from ...engine.metering import QuotaError, charge_snapshot
from ...engine.state import Company
from ...engine.views import snapshot, whoami
from ...engine.world import World
from ...models.responses import EventsResponse, StateSnapshot, TelemetrySnapshot, WhoamiResponse, WsTicketResponse
from ...physics.constants import COMPANY_HISTORY_WINDOW_TICKS
from ..deps import get_world, require_company
from ..errors import ApiError

router = APIRouter(prefix="/v1/company", tags=["Company & Streaming"])
TICKET_TTL_S = 60


@router.get("/whoami", response_model=WhoamiResponse, summary="Wait-free handshake ($0)")
async def get_whoami(co: Company = Depends(require_company), world: World = Depends(get_world)):
    return whoami(world, co)


@router.post("/ws-ticket", response_model=WsTicketResponse, summary="Mint a 60 s single-use WebSocket ticket ($0)")
async def ws_ticket(co: Company = Depends(require_company), world: World = Depends(get_world)):
    now = time.time()
    for t, (_, exp) in list(world.tickets.items()):
        if exp < now:
            del world.tickets[t]
    tkt = "wst-" + secrets.token_hex(16)
    world.tickets[tkt] = (co.company_id, now + TICKET_TTL_S)
    return {"ok": True, "ticket": tkt, "expires_in_seconds": TICKET_TTL_S, "scope": f"team:{co.company_id}"}


def _snapshot(world: World, co: Company, full: bool) -> JSONResponse:
    try:
        fee = charge_snapshot(world, co, full)
    except QuotaError as e:
        raise ApiError(e.status, e.body, e.headers)
    body = snapshot(world, co, compact=not full)
    body["dsn_fee_charged_usd"] = fee
    return JSONResponse(body, headers={"X-DSN-Fee-USD": f"{fee:.2f}"})


@router.get("/telemetry", response_model=TelemetrySnapshot,
            summary="Cold-recovery snapshot (compact default; ?compact=0 full) — DSN metered")
async def telemetry(compact: int = Query(1, ge=0, le=1), co: Company = Depends(require_company), world: World = Depends(get_world)):
    """2 free compact pulls per 16 ticks ($150–$5,000 overage); `?compact=0` counts as a full pull
    (1 free per 32 ticks, $2,500–$25,000 overage). Omits geo_scans, recent_flights, recent_action_results,
    private_events and dm_inbox — ingest those from the stream."""
    return _snapshot(world, co, full=(compact == 0))


@router.get("/state", response_model=StateSnapshot, summary="Full cold-recovery snapshot (1 free / 32 ticks)")
async def state(co: Company = Depends(require_company), world: World = Depends(get_world)):
    return _snapshot(world, co, full=True)


@router.get("/events", response_model=EventsResponse, summary="16-tick clamped catch-up feed ($0)")
async def events(since_tick: int = Query(0, ge=0), co: Company = Depends(require_company), world: World = Depends(get_world)):
    lo = max(since_tick, world.tick - COMPANY_HISTORY_WINDOW_TICKS + 1)
    pk = [p for p in co.private_events if p["tick"] >= lo]
    by = lambda k: [p["data"] | {"seq": p["seq"]} for p in pk if p["kind"] == k]  # noqa: E731
    return {"tick": world.tick, "since_tick": lo, "events": by("event"), "action_results": by("action_receipt"),
            "command_queued": by("command_queued"), "flight_playbacks": by("flight_playback"), "geo_scans": by("recon_geoscan"),
            "assay_discoveries": by("assay_discovery"), "order_fills": by("order_fill"), "dms": by("dm_received"),
            "comms": [m for m in world.comms if m["tick"] >= lo]}

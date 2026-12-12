"""POST /v1/company/actions — enqueue 1..=64 typed actions for the next tick boundary.

* Strict validation (extra='forbid' everywhere): any unknown field rejects the whole batch with 400.
* > 64 actions in a batch -> 400; > 64 queued for the next tick -> 429.
* Duplicate idempotency_key -> `{"queued": 0, "deduplicated": true}` (nothing re-queued).
* HTTP 200 means *queued*; the result arrives as an `action_receipt` stream packet.
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends

from ...engine.queue import QueueFull
from ...engine.queue import enqueue as _enqueue
from ...engine.state import Company
from ...engine.world import World
from ...models.actions import ActionBatch
from ...models.responses import ActionsQueuedResponse
from ..deps import get_world, require_company
from ..errors import ApiError

router = APIRouter(tags=["Actions"])


def enqueue(world: World, co: Company, batch: ActionBatch) -> dict:
    try:
        return _enqueue(world, co, batch)
    except QueueFull as e:
        raise ApiError(429, {"error": "action_queue_full", "message": str(e), "retry_after_seconds": 1}, {"Retry-After": "1"})


@router.post("/v1/company/actions", response_model=ActionsQueuedResponse,
             summary="Enqueue 1..=64 typed actions (48 kinds) for the next tick boundary ($0)")
async def post_actions(batch: ActionBatch = Body(...), co: Company = Depends(require_company), world: World = Depends(get_world)):
    """Always send a deterministic `idempotency_key`. See /docs/actions for all 48 kinds."""
    return enqueue(world, co, batch)

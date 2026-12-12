"""Action queue admission shared by REST, MCP and bots (docs_actions §1, docs_protocol §2).

* > 64 queued for the next tick -> QueueFull (HTTP 429).
* Duplicate idempotency_key -> {"queued": 0, "deduplicated": true}.
"""

from __future__ import annotations

from .state import Company
from .world import World

MAX_QUEUED_PER_TICK = 64
IDEMPOTENCY_MEMORY = 20_000  # INVENTED: keys remembered per company


class QueueFull(Exception):
    def __init__(self, pending: int, tick: int):
        super().__init__(f"{pending} actions already queued for tick {tick} (cap 64)")


def enqueue(world: World, co: Company, batch) -> dict:
    key = batch.idempotency_key
    if key is not None and key in co.idempotency:
        return {"ok": True, "company_id": co.company_id, "queued": 0, "deduplicated": True,
                "first_seen_tick": co.idempotency[key]["tick"]}
    if len(co.pending) + len(batch.actions) > MAX_QUEUED_PER_TICK:
        raise QueueFull(len(co.pending), world.tick + 1)
    co.pending.extend(batch.actions)
    if key is not None:
        co.idempotency[key] = {"tick": world.tick, "queued": len(batch.actions)}
        if len(co.idempotency) > IDEMPOTENCY_MEMORY:
            for k in list(co.idempotency)[: len(co.idempotency) - IDEMPOTENCY_MEMORY]:
                del co.idempotency[k]
    return {"ok": True, "company_id": co.company_id, "queued": len(batch.actions), "deduplicated": False,
            "execute_tick": world.tick + 1}

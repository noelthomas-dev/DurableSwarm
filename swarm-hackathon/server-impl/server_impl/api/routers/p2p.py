"""P2P service listings (public, optional Bearer) and the caller's bilateral contracts (Bearer)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ...engine.state import Company
from ...engine.world import World
from ...models.responses import ContractsResponse, ListingsResponse
from ..deps import get_world, optional_company, require_company

router = APIRouter(prefix="/v1/p2p", tags=["P2P"])


@router.get("/listings", response_model=ListingsResponse, summary="Commercial service listings ($0)")
async def listings(service_kind: str | None = Query(None), node_id: str | None = Query(None),
             co: Company | None = Depends(optional_company), world: World = Depends(get_world)):
    rows = [dict(x, mine=(co is not None and x["company_id"] == co.company_id)) for x in world.listings.values()
            if x["status"] == "active" and (service_kind is None or x["service_kind"] == service_kind)
            and (node_id is None or x["node_id"] == node_id)]
    return {"tick": world.tick, "listings": rows}


@router.get("/contracts", response_model=ContractsResponse, summary="Caller's bilateral P2P contracts ($0)")
async def contracts(co: Company = Depends(require_company), world: World = Depends(get_world)):
    mine = [c for c in world.contracts.values() if co.company_id in (c["proposer_id"], c["counterparty_id"])]
    return {"tick": world.tick, "contracts": mine,
            "proposed": [c for c in mine if c["status"] == "proposed"],
            "active": [c for c in mine if c["status"] == "active"],
            "completed": [c for c in mine if c["status"] == "completed"],
            "defaulted": [c for c in mine if c["status"] == "defaulted"]}

"""Public market data ($0): /v1/market/macro, /v1/market/orderbook (alias /v1/p2p/orderbook),
/v1/rfps (optional Bearer reveals my_bid), /v1/leaderboard (optional Bearer unredacts own row), /v1/comms."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ...data.catalog import macro_economy
from ...data.economy import MACRO_CURVES
from ...engine.rfp_generator import public_view
from ...engine.state import Company
from ...engine.views import leaderboard
from ...engine.world import World
from ...models.responses import CommsResponse, LeaderboardResponse, MacroResponse, OrderbookResponse, RfpsResponse
from ...physics.constants import COMPANY_HISTORY_WINDOW_TICKS
from ..deps import get_world, optional_company

router = APIRouter(tags=["Markets, RFPs & Leaderboard"])


def macro_body(world: World) -> dict:
    from ...physics.economy import macro_price
    curves = {}
    for cid, cv in MACRO_CURVES.items():
        q = world.macro_q_last.get(cid, 0.0)
        curves[cid] = {"p_base": cv["p_base"], "unit": cv.get("unit"), "elasticity": cv.get("elasticity", 0.65),
                       "q_world_last_tick": q, "current_price": round(macro_price(cid, q, world.tick), 2),
                       "commodity_prices": cv.get("commodity_prices")}
        try:
            from ...data.catalog import q_cap
            curves[cid]["q_cap"] = round(q_cap(cid, world.tick), 3)
        except Exception:
            pass
    return {"tick": world.tick, "batch_clearing_interval_ticks": 1, "clearing_fee_bps": 50,
            "beamed_energy_usd_per_mwh": curves["beamed_energy"]["current_price"],
            "orbital_compute_usd_per_pflop_tick": curves["orbital_compute"]["current_price"],
            "zero_g_manufacturing_usd_per_t": curves["zero_g_manufacturing"]["current_price"],
            "rare_metals_usd_per_t": curves["rare_metals"]["current_price"],
            "curves": curves, "macro_economy": macro_economy(world.tick)}


@router.get("/v1/market/macro", response_model=MacroResponse, summary="Earth export demand curves (wait-free)")
async def macro(world: World = Depends(get_world)):
    return macro_body(world)


def _orderbook(world: World, node_id: str | None, commodity: str | None) -> dict:
    orders = [o for o in world.orders.values() if (node_id is None or o.node_id == node_id)
              and (commodity is None or o.commodity == commodity)]
    rows = [{"order_id": o.order_id, "company_id": o.company_id, "node_id": o.node_id, "commodity": o.commodity,
             "side": o.side, "limit_price": o.limit_price, "quantity": o.quantity, "remaining": round(o.remaining, 6),
             "placed_tick": o.placed_tick, "expires_tick": o.expires_tick} for o in orders]
    trades = [t for t in world.recent_trades if (node_id is None or t["node_id"] == node_id)
              and (commodity is None or t["commodity"] == commodity)]
    return {"tick": world.tick, "node_id": node_id, "commodity": commodity, "orders": rows,
            "bids": sorted([r for r in rows if r["side"] == "buy"], key=lambda r: -r["limit_price"]),
            "asks": sorted([r for r in rows if r["side"] == "sell"], key=lambda r: r["limit_price"]),
            "recent_trades": trades, "clearing_fee_bps": 50, "macro_economy": macro_economy(world.tick)}


@router.get("/v1/market/orderbook", response_model=OrderbookResponse, summary="Resting P2P limit orders + 16-tick tape")
async def orderbook(node_id: str | None = Query(None), commodity: str | None = Query(None), world: World = Depends(get_world)):
    return _orderbook(world, node_id, commodity)


@router.get("/v1/p2p/orderbook", include_in_schema=False)
async def orderbook_alias(node_id: str | None = Query(None), commodity: str | None = Query(None), world: World = Depends(get_world)):
    return _orderbook(world, node_id, commodity)


def public_utilities(world: World) -> list[dict]:
    out = []
    for co in world.companies.values():
        for a in co.assemblies.values():
            if a.tariff and a.tariff.get("public_access"):
                out.append({"company_id": co.company_id, "assembly_id": a.assembly_id, "label": a.label,
                            "node_id": a.node_id, "tariff": a.tariff})
        for p in co.pads.values():
            if p.public_access:
                out.append({"company_id": co.company_id, "pad_id": p.pad_id, "node_id": p.spaceport_id, "kind": "earth_pad",
                            "tariff": {"public_access": True, "launch_fee_usd": p.launch_fee_usd,
                                       "dish_peering_fee_usd": p.dish_peering_fee_usd},
                            "operational": p.operational_tick <= world.tick})
    return out


@router.get("/v1/rfps", response_model=RfpsResponse, summary="Sealed-bid RFPs, consortiums, public utilities")
async def rfps(co: Company | None = Depends(optional_company), world: World = Depends(get_world)):
    cid = co.company_id if co else None
    return {"tick": world.tick,
            "rfps": [public_view(r, cid) for r in sorted(world.rfps.values(), key=lambda r: r["opened_tick"], reverse=True)][:64],
            "consortiums": [{k: (v if k != "legs" else [{kk: vv for kk, vv in leg.items() if not kk.startswith("_")} for leg in v])
                             for k, v in c.items()} for c in world.consortiums.values()],
            "public_utilities": public_utilities(world)}


@router.get("/v1/leaderboard", response_model=LeaderboardResponse, summary="Live NEV rankings")
async def get_leaderboard(co: Company | None = Depends(optional_company), world: World = Depends(get_world)):
    return leaderboard(world, co)


@router.get("/v1/comms", response_model=CommsResponse, summary="16-tick public broadcast feed")
async def comms(since_tick: int = Query(0, ge=0), world: World = Depends(get_world)):
    lo = max(since_tick, world.tick - COMPANY_HISTORY_WINDOW_TICKS + 1)
    return {"tick": world.tick, "since_tick": lo, "messages": [m for m in world.comms if m["tick"] >= lo]}

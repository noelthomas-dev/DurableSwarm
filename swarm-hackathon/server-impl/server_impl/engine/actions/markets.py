"""Markets, Credit & Sealed RFPs (6 actions).

Documented: spot buys at ask (1.07x mid) x exponential AMM impact x regional multiplier, |delta| <= 500 t;
non-export sales take a 0.50x scrap haircut; export sales go into the 4 macro demand curves;
orders <= 32 resting per company, 50 bps clearing fee, physical custody; credit $1.0M / $2.5M post-orbit,
2% origination, 0.00015/tick interest; RFP bids 35%..100% of ceiling with a 10% bond.
INVENTED: AMM net-flow state per commodity decaying 5% per tick (makes prices respond to buying),
buy escrow includes the 50 bps fee, one live bid per company per RFP (re-bids replace).
"""

from __future__ import annotations

import math

from ..state import Order
from ..world import ActionError
from .common import add_inventory, take_inventory, v

MAX_RESTING_ORDERS = 32
FEE_RATE = 0.005


def _earth_hub(world, co, node_id: str) -> str:
    sid = world.resolve_spaceport(co, node_id)
    if sid not in world.spaceports:
        raise ActionError(f"spot_trade is only available at Earth spaceports ('earth' = home), not '{node_id}'")
    return sid


def spot_quote(world, sid: str, commodity: str, delta: float) -> tuple[float, str]:
    """Return (total_usd, note) for a spot trade of `delta` tonnes at spaceport `sid`."""
    from ...physics import economy as eco
    c = world.commodities[commodity]
    sp = world.spaceports[sid]
    mid = float(c["earth_mid_price_usd_per_t"])
    k = float(c.get("amm_k", 0.00026))
    flow = world.amm_flow.get(commodity, 0.0)
    if delta > 0:
        mult = float(sp.get("propellant_cost_mult", 1.0)) if c.get("category") == "propellant" else 1.0
        unit = eco.spot_buy_price(mid * math.exp(k * flow), delta, k, mult)
        return unit * delta, "buy"
    qty = -delta
    curve = c.get("export_curve")
    if curve:
        from ...data.economy import MACRO_CURVES
        base = float(c.get("export_price_usd_per_t") or MACRO_CURVES[curve]["p_base"])
        total = eco.export_revenue(curve, base, world.macro_q.get(curve, 0.0), qty, world.tick)
        return total, "export"
    unit = 0.5 * mid * math.exp(k * flow) * (1.0 - math.exp(-k * qty)) / (k * qty) if qty > 0 else 0.0
    return unit * qty, "scrap"


def spot_trade(world, co, a):
    sid = _earth_hub(world, co, a.node_id)
    com = v(a.commodity)
    c = world.commodities[com]
    d = float(a.delta_tonnes)
    if d == 0:
        raise ActionError("delta_tonnes must be non-zero")
    if d > 0:
        if not c.get("earth_buyable", True):
            raise ActionError(f"{com} is not sold on Earth (it must be produced in space)")
        total, _ = spot_quote(world, sid, com, d)
        world.charge(co, total, f"spot buy {d:.1f} t {com}")
        add_inventory(co, sid, com, d)
        world.amm_flow[com] = world.amm_flow.get(com, 0.0) + d
        return {"summary": f"Bought {d:.2f} t {com} at {sid} for ${total:,.2f} (${total / d:,.2f}/t)",
                "cost_usd": round(total, 2)}
    qty = -d
    take_inventory(co, sid, com, qty)
    total, how = spot_quote(world, sid, com, d)
    co.cash += total
    if how == "export":
        curve = c["export_curve"]
        world.macro_q[curve] = world.macro_q.get(curve, 0.0) + qty
        co.export_revenue_usd += total
    world.amm_flow[com] = world.amm_flow.get(com, 0.0) - qty
    return {"summary": f"Sold {qty:.2f} t {com} at {sid} ({how}) for ${total:,.2f}", "proceeds_usd": round(total, 2)}


def post_market_order(world, co, a):
    node = world.resolve_spaceport(co, a.node_id)
    if world.node(node) is None:
        raise ActionError(f"unknown node '{a.node_id}'")
    mine = [o for o in world.orders.values() if o.company_id == co.company_id]
    if len(mine) >= MAX_RESTING_ORDERS:
        raise ActionError("resting order cap reached (32)")
    com = v(a.commodity)
    side = v(a.side)
    qty = float(a.quantity)
    price = float(a.limit_price)
    oid = world.new_id("ord")
    o = Order(order_id=oid, company_id=co.company_id, node_id=node, commodity=com, side=side, limit_price=price,
              quantity=qty, remaining=qty, placed_tick=world.tick, expires_tick=world.tick + int(a.ttl_ticks))
    if side == "buy":
        esc = qty * price * (1.0 + FEE_RATE)
        world.charge(co, esc, "buy order escrow")
        co.escrow_cash += esc
        o.escrow_cash = esc
    else:
        take_inventory(co, node, com, qty)
        o.escrow_goods = qty
    world.orders[oid] = o
    return {"summary": f"Posted {side} {qty:.2f} t {com} @ ${price:,.2f} at {node} ({oid}, ttl {a.ttl_ticks})",
            "created_id": oid}


def refund_order(world, o: Order) -> None:
    co = world.companies.get(o.company_id)
    if co is None:
        return
    if o.side == "buy" and o.escrow_cash > 0:
        co.cash += o.escrow_cash
        co.escrow_cash -= o.escrow_cash
        o.escrow_cash = 0.0
    elif o.side == "sell" and o.escrow_goods > 0:
        add_inventory(co, o.node_id, o.commodity, o.escrow_goods)
        o.escrow_goods = 0.0


def cancel_market_order(world, co, a):
    o = world.orders.get(a.order_id)
    if o is None or o.company_id != co.company_id:
        raise ActionError(f"unknown order '{a.order_id}'")
    refund_order(world, o)
    del world.orders[a.order_id]
    return {"summary": f"Cancelled {a.order_id}; escrow refunded"}


def draw_credit(world, co, a):
    from ...data.economy import CREDIT
    limit = world.credit_limit(co)
    amt = float(a.amount)
    if co.credit_debt + amt > limit + 1e-6:
        raise ActionError(f"exceeds Venture Credit ceiling ${limit:,.0f} (debt ${co.credit_debt:,.0f})")
    fee = amt * float(CREDIT.get("origination_fee_frac", 0.02))
    co.credit_debt += amt
    co.cash += amt - fee
    return {"summary": f"Drew ${amt:,.0f} Venture Credit (origination fee ${fee:,.0f}); debt ${co.credit_debt:,.0f}"}


def repay_credit(world, co, a):
    amt = min(float(a.amount), co.credit_debt)
    if amt <= 0:
        raise ActionError("no outstanding credit debt")
    world.charge(co, amt, "credit repayment")
    co.credit_debt -= amt
    return {"summary": f"Repaid ${amt:,.0f}; debt ${co.credit_debt:,.0f}"}


def submit_rfp_bid(world, co, a):
    r = world.rfps.get(a.rfp_id)
    if r is None:
        raise ActionError(f"unknown rfp '{a.rfp_id}'")
    if r["status"] != "open" or world.tick >= r["bid_deadline_tick"]:
        raise ActionError(f"{a.rfp_id} is closed for bidding (deadline tick {r['bid_deadline_tick']})")
    ceiling = float(r["ceiling_usd"])
    ask = float(a.ask_payout)
    if not (0.35 * ceiling - 1e-6 <= ask <= ceiling + 1e-6):
        raise ActionError(f"ask_payout must be within 35%..100% of ceiling ${ceiling:,.0f}")
    bond = 0.10 * ask
    prev = r["bids"].get(co.company_id)
    if prev:
        co.cash += prev["bond"]
        co.escrow_cash -= prev["bond"]
    try:
        world.charge(co, bond, "RFP performance bond")
    except ActionError:
        if prev:
            co.cash -= prev["bond"]
            co.escrow_cash += prev["bond"]
        raise
    co.escrow_cash += bond
    bid_id = world.new_id("bid")
    r["bids"][co.company_id] = {"bid_id": bid_id, "company_id": co.company_id, "ask_payout": ask, "bond": bond,
                                "tick": world.tick}
    return {"summary": f"Sealed bid {bid_id} on {a.rfp_id}: ask ${ask:,.0f} (bond ${bond:,.0f} escrowed)",
            "created_id": bid_id}


HANDLERS = {
    "spot_trade": spot_trade,
    "post_market_order": post_market_order,
    "cancel_market_order": cancel_market_order,
    "draw_credit": draw_credit,
    "repay_credit": repay_credit,
    "submit_rfp_bid": submit_rfp_bid,
}

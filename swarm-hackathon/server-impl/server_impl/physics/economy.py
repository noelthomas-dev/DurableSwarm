"""Market mechanics and Net Economic Value (docs_physics §6).

Documented:
  * Earth spot buys execute at ask (1 + bid_ask_spread/2 = 1.07x mid) x continuous,
    path-independent exponential AMM impact (k = 0.00026 chemical propellants,
    k = 0.0052 xenon/metals/parts) x regional spaceport multiplier;
  * non-export goods sold back to Earth take a 0.50x scrap haircut;
  * 4 elastic export demand curves P(Q_world) = P_base / (1 + 0.65 * Q_world / Q_cap(tick));
  * P2P orderbook: one volume-maximising uniform price P* per (node_id, commodity) per tick,
    50 bps clearing fee, physical custody, self-trade blocked;
  * NEV = liquid cash + escrowed cash + appraised active off-Earth infrastructure
    (1.10x active; <= 5% health wrecks 0.05x) + active fleets, stowed kits, recovered
    boosters & secondary Earth pads + conservative hub stockpiles - credit debt.

INVENTED: the AMM state variable (net tonnes bought from the hub, q0; callers decay it),
integration of the export curve over the sold quantity, tie-breaking for P* (max volume,
then min imbalance, then the median tied price), the 50 bps fee being charged to EACH side,
and the 0.9x "conservative" stockpile appraisal factor.
"""

from __future__ import annotations

import math

from ..data import economy as econ
from ..data.catalog import q_cap
from ..data.commodities import COMMODITIES

ASK_MULT = 1.0 + econ.BID_ASK_SPREAD / 2.0  # 1.07
BID_MULT = 1.0 - econ.BID_ASK_SPREAD / 2.0  # 0.93
FEE_FRAC = econ.CLEARING_FEE_BPS / 10_000.0
STOCKPILE_APPRAISAL = 0.9  # INVENTED


# ------------------------------------------------------------------ AMM spot
def amm_cost(base_price: float, k: float, q0: float, dq: float) -> float:
    """Integral of base * exp(k*q) dq from q0 to q0+dq (signed; path-independent)."""
    if abs(k) < 1e-15:
        return base_price * dq
    return base_price / k * (math.exp(k * (q0 + dq)) - math.exp(k * q0))


def spot_buy_quote(mid: float, qty: float, k: float, regional_mult: float = 1.0, q0: float = 0.0) -> dict:
    """Cost of buying `qty` tonnes from an Earth hub whose AMM state is q0 (net tonnes bought)."""
    if qty <= 0:
        raise ValueError("qty must be positive")
    ask = mid * ASK_MULT * regional_mult
    total = amm_cost(ask, k, q0, qty)
    return {"unit_price": total / qty, "total_usd": total, "ask": ask, "q_after": q0 + qty}


def spot_buy_price(mid: float, qty: float, k: float, regional_mult: float = 1.0, q0: float = 0.0) -> float:
    """Average unit price (USD/t) for a buy of `qty` tonnes."""
    return spot_buy_quote(mid, qty, k, regional_mult, q0)["unit_price"]


def macro_price(curve_id: str, q_world: float, tick: int, p_base: float | None = None) -> float:
    c = econ.MACRO_CURVES[curve_id]
    pb = c["p_base"] if p_base is None else p_base
    return pb / (1.0 + c["elasticity"] * (q_world / q_cap(curve_id, tick)))


def export_revenue(curve_id: str, p_base: float, q_world0: float, qty: float, tick: int) -> float:
    """Integral of the demand curve from Q_world0 to Q_world0 + qty (INVENTED integration)."""
    c = econ.MACRO_CURVES[curve_id]
    qc = q_cap(curve_id, tick)
    a = c["elasticity"] / qc
    return p_base / a * math.log((1 + a * (q_world0 + qty)) / (1 + a * q_world0))


def spot_sell_quote(commodity: str, qty: float, *, tick: int = 0, regional_mult: float = 1.0,
                    q0: float = 0.0, q_world0: float = 0.0, provenance_export: bool = True) -> dict:
    """Proceeds of selling `qty` tonnes to Earth.

    Space exports (refined_rare, pgms, zero-g goods, ...) with off-Earth provenance hit the
    macro demand curve; everything else is bought back at bid x 0.50 scrap haircut with
    downward AMM impact.
    """
    if qty <= 0:
        raise ValueError("qty must be positive")
    c = COMMODITIES[commodity]
    curve = c.get("export_curve")
    if curve and provenance_export:
        total = export_revenue(curve, c["export_price_usd_per_t"], q_world0, qty, tick)
        return {"unit_price": total / qty, "total_usd": total, "curve": curve, "haircut": 1.0, "q_world_after": q_world0 + qty}
    bid = c["earth_mid_price_usd_per_t"] * BID_MULT * regional_mult * econ.SCRAP_HAIRCUT
    k = c["amm_k"]
    # selling lowers the AMM state: integrate bid*exp(k*q) from q0-qty to q0
    total = amm_cost(bid, k, q0 - qty, qty)
    return {"unit_price": total / qty, "total_usd": total, "curve": None, "haircut": econ.SCRAP_HAIRCUT, "q_after": q0 - qty}


def spot_sell_price(commodity: str, qty: float, **kw) -> float:
    return spot_sell_quote(commodity, qty, **kw)["unit_price"]


# ------------------------------------------------------------------ batch auction
def clear_uniform_price(bids: list[dict], asks: list[dict], fee_frac: float = FEE_FRAC) -> tuple[float | None, list[dict]]:
    """Uniform-price batch auction for one (node_id, commodity) book.

    Orders are dicts with id, company_id, price (limit), quantity, and optional seq (time
    priority; lower = earlier). Returns (P*, fills). Each fill:
    {buy_order_id, sell_order_id, buyer_id, seller_id, price, quantity, notional_usd,
     buyer_fee_usd, seller_fee_usd}. Self-trades are never matched.
    """
    if not bids or not asks:
        return None, []
    prices = sorted({o["price"] for o in bids} | {o["price"] for o in asks})

    def match(p: float) -> list[dict]:
        elig_b = sorted([dict(o, _rem=o["quantity"]) for o in bids if o["price"] >= p],
                        key=lambda o: (-o["price"], o.get("seq", 0)))
        elig_a = sorted([dict(o, _rem=o["quantity"]) for o in asks if o["price"] <= p],
                        key=lambda o: (o["price"], o.get("seq", 0)))
        out: list[dict] = []
        for b in elig_b:
            for a in elig_a:
                if b["_rem"] <= 1e-12:
                    break
                if a["_rem"] <= 1e-12 or a["company_id"] == b["company_id"]:
                    continue  # self-trade blocked
                q = min(b["_rem"], a["_rem"])
                b["_rem"] -= q
                a["_rem"] -= q
                out.append((b, a, q))
        return out

    best = None  # (matched volume, -imbalance)
    tied: list[float] = []
    for p in prices:
        d = sum(o["quantity"] for o in bids if o["price"] >= p)
        s_ = sum(o["quantity"] for o in asks if o["price"] <= p)
        vol = sum(q for _, _, q in match(p))
        if vol <= 1e-12:
            continue
        key = (round(vol, 9), -round(abs(d - s_), 9))
        if best is None or key > best:
            best, tied = key, [p]
        elif key == best:
            tied.append(p)
    if best is None:
        return None, []
    p_star = tied[(len(tied) - 1) // 2] if len(tied) % 2 == 1 else 0.5 * (tied[len(tied) // 2 - 1] + tied[len(tied) // 2])
    pairs = match(p_star)
    if not pairs:  # midpoint between two tied prices may lose eligibility; fall back to lower tied price
        p_star = tied[(len(tied) - 1) // 2]
        pairs = match(p_star)
    fills: list[dict] = []
    for b, a, q in pairs:
        notional = q * p_star
        fills.append({
            "buy_order_id": b["id"], "sell_order_id": a["id"],
            "buyer_id": b["company_id"], "seller_id": a["company_id"],
            "price": p_star, "quantity": q, "notional_usd": notional,
            "buyer_fee_usd": notional * fee_frac, "seller_fee_usd": notional * fee_frac,
        })
    if not fills:
        return None, []
    return p_star, fills


# ------------------------------------------------------------------ NEV
def compute_nev(s: dict) -> dict:
    """NEV per docs §6. `s` keys (all optional, USD): liquid_cash, escrowed_cash,
    off_earth_infra [(appraised_value, health)], active_fleets_value, stowed_kits_value,
    recovered_boosters_value, secondary_pads_value, hub_stockpiles_value, credit_debt."""
    infra = 0.0
    for value, health in s.get("off_earth_infra", []):
        infra += value * (0.05 if health <= 0.05 else 1.10)
    parts = {
        "liquid_cash": s.get("liquid_cash", 0.0),
        "escrowed_cash": s.get("escrowed_cash", 0.0),
        "off_earth_infrastructure": infra,
        "active_fleets": s.get("active_fleets_value", 0.0),
        "stowed_kits": s.get("stowed_kits_value", 0.0),
        "recovered_boosters": s.get("recovered_boosters_value", 0.0),
        "secondary_earth_pads": s.get("secondary_pads_value", 0.0),
        "hub_stockpiles": s.get("hub_stockpiles_value", 0.0) * STOCKPILE_APPRAISAL,
        "credit_debt": -abs(s.get("credit_debt", 0.0)),
    }
    parts["net_economic_value"] = sum(parts.values())
    return parts

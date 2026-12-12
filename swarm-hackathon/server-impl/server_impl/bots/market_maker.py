"""Market-maker bot ("Lagrange Liquidity", Cape Canaveral): stocks propellant via spot buys, then keeps
two-sided resting limit orders on the uniform-price batch books at Cape Canaveral and Kourou, re-quoting
every 20 ticks around (inventory-adjusted) Earth mid prices. Strategy INVENTED."""

from __future__ import annotations

from .base import Bot

BOOKS = ("earth_cape_canaveral", "earth_kourou")
COMMODITIES = ("lox", "lch4", "lh2", "rp1")
STOCK_T = {"lox": 200.0, "lch4": 80.0, "lh2": 30.0, "rp1": 80.0}  # INVENTED
QUOTE_T = {"lox": 50.0, "lch4": 20.0, "lh2": 8.0, "rp1": 20.0}
REQUOTE_EVERY = 20


class MarketMakerBot(Bot):
    name = "Lagrange Liquidity (bot)"
    home = "earth_cape_canaveral"
    period = 1

    def act(self) -> None:
        w, co, st = self.world, self.co, self.state
        if "stocked" not in st:
            st["stocked"] = w.tick
            acts = []
            for node in BOOKS:
                for com in COMMODITIES:
                    acts.append({"kind": "spot_trade", "node_id": node, "commodity": com, "delta_tonnes": STOCK_T[com]})
            self.submit(acts, key=f"mm-stock-{w.tick}")
            return
        if (w.tick - st["stocked"]) % REQUOTE_EVERY != 1:
            return
        acts = [{"kind": "cancel_market_order", "order_id": o.order_id} for o in w.orders.values() if o.company_id == co.company_id]
        for node in BOOKS:
            for com in COMMODITIES:
                mid = float(w.commodities[com]["earth_mid_price_usd_per_t"])
                have = co.inv(node).get(com, 0.0)
                skew = 1.0 - 0.02 * ((have - STOCK_T[com]) / STOCK_T[com])
                if have >= QUOTE_T[com]:
                    acts.append({"kind": "post_market_order", "node_id": node, "commodity": com, "side": "sell",
                                 "limit_price": round(mid * 1.045 * skew, 2), "quantity": QUOTE_T[com], "ttl_ticks": REQUOTE_EVERY + 2})
                acts.append({"kind": "post_market_order", "node_id": node, "commodity": com, "side": "buy",
                             "limit_price": round(mid * 0.93 * skew, 2), "quantity": QUOTE_T[com], "ttl_ticks": REQUOTE_EVERY + 2})
        self.submit(acts[:64], key=f"mm-quote-{w.tick}")

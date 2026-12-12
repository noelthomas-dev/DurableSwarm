"""Spot AMM, macro curves, uniform-price batch clearing and NEV (fork C)."""

from server_impl.data.commodities import COMMODITIES
from server_impl.data.spaceports import SPACEPORTS_BY_ID
from server_impl.physics import economy


def test_amm_monotonic_and_ask():
    mid = 100.0
    small = economy.spot_buy_price(mid, 0.001, 0.00026)
    assert abs(small - 107.0) < 0.01
    prices = [economy.spot_buy_price(mid, q, 0.0052) for q in (1, 10, 100, 500)]
    assert prices == sorted(prices) and prices[-1] > prices[0]
    # path independence: two half buys == one full buy
    a = economy.spot_buy_quote(mid, 50, 0.0052)
    b = economy.spot_buy_quote(mid, 50, 0.0052, q0=50)
    full = economy.spot_buy_quote(mid, 100, 0.0052)
    assert abs(a["total_usd"] + b["total_usd"] - full["total_usd"]) < 1e-6


def test_quickstart_fuel_order_cost():
    mult = SPACEPORTS_BY_ID["earth_cape_canaveral"]["propellant_cost_mult"]
    total = sum(
        economy.spot_buy_quote(COMMODITIES[c]["earth_mid_price_usd_per_t"], q, COMMODITIES[c]["amm_k"], mult)["total_usd"]
        for c, q in (("lox", 415.0), ("lch4", 91.0), ("lh2", 16.0))
    )
    assert 150_000 < total < 400_000


def test_sell_haircut_and_exports():
    s = economy.spot_sell_quote("lox", 1.0)
    assert abs(s["unit_price"] - 220 * 0.93 * 0.5) < 0.5
    e = economy.spot_sell_quote("pgms", 0.001, tick=0)
    assert abs(e["unit_price"] - 105_000.0) < 5.0


def test_macro_curve_base():
    for cid, pb in (("beamed_energy", 480.0), ("orbital_compute", 620.0), ("zero_g_manufacturing", 175_000.0), ("rare_metals", 105_000.0)):
        assert economy.macro_price(cid, 0.0, 0) == pb
        assert economy.macro_price(cid, 100.0, 0) < pb


def test_uniform_price_clearing():
    bids = [{"id": "b1", "company_id": "A", "price": 110.0, "quantity": 10, "seq": 1},
            {"id": "b2", "company_id": "B", "price": 100.0, "quantity": 10, "seq": 2}]
    asks = [{"id": "a1", "company_id": "C", "price": 95.0, "quantity": 15, "seq": 3},
            {"id": "a2", "company_id": "D", "price": 105.0, "quantity": 10, "seq": 4}]
    p, fills = economy.clear_uniform_price(bids, asks)
    assert p is not None and 95.0 <= p <= 110.0
    vol = sum(f["quantity"] for f in fills)
    assert abs(vol - 15) < 1e-9
    assert all(f["price"] == p for f in fills)
    assert abs(fills[0]["buyer_fee_usd"] - fills[0]["notional_usd"] * 0.005) < 1e-9


def test_self_trade_blocked():
    bids = [{"id": "b1", "company_id": "A", "price": 100.0, "quantity": 5}]
    asks = [{"id": "a1", "company_id": "A", "price": 90.0, "quantity": 5}]
    p, fills = economy.clear_uniform_price(bids, asks)
    assert fills == [] and p is None
    asks.append({"id": "a2", "company_id": "B", "price": 95.0, "quantity": 2})
    p, fills = economy.clear_uniform_price(bids, asks)
    assert len(fills) == 1 and fills[0]["seller_id"] == "B" and fills[0]["quantity"] == 2


def test_nev():
    n = economy.compute_nev({"liquid_cash": 100.0, "escrowed_cash": 10.0, "off_earth_infra": [(100.0, 1.0), (100.0, 0.01)], "credit_debt": 50.0})
    assert abs(n["net_economic_value"] - (100 + 10 + 110 + 5 - 50)) < 1e-9

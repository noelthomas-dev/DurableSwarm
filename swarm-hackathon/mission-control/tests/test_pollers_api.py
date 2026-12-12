"""Poller handlers on real response bodies captured from the practice server, derived views, and the query API."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from mission_control.api import create_app
from mission_control.bus import Bus
from mission_control.config import load_settings
from mission_control.db import Store
from mission_control.pollers import Pollers, implied_supply

FIX = Path(__file__).parent / "fixtures"


def fx(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text())


def make(tmp_path):
    s = load_settings(db_path=tmp_path / "p.db", token="sr-test", api_url="http://fake")
    store = Store(s.db_path)
    p = Pollers(s, store, client=None, bus=Bus(), tick_source=lambda: 100)
    return s, store, p


def test_implied_supply_inverts_curve():
    q, sat = implied_supply(620.0, 620.0 / (1 + 0.65 * 0.5), 90.0, 0.65)
    assert abs(q - 45.0) < 1e-9 and abs(sat - 0.5) < 1e-9
    assert implied_supply(620.0, 620.0, 90.0, 0.65) == (0.0, 0.0)


def test_handlers_store_time_series_and_triggers(tmp_path):
    s, store, p = make(tmp_path)
    p._handle("whoami", fx("company_whoami"), 66)
    p._handle("leaderboard", fx("leaderboard"), 66)
    p._handle("macro", fx("market_macro"), 66)
    p._handle("orderbook", fx("market_orderbook"), 66)
    p._handle("rfps", fx("rfps"), 66)
    p._handle("listings", fx("p2p_listings"), 66)
    p._handle("comms", fx("comms"), 66)
    assert p.company_id == "co_05"
    assert store.one("SELECT COUNT(*) AS n FROM leaderboard")["n"] == 5
    assert store.one("SELECT COUNT(*) AS n FROM macro_curves")["n"] == 4
    assert store.one("SELECT COUNT(*) AS n FROM book_top")["n"] > 0
    assert store.one("SELECT COUNT(*) AS n FROM rfps")["n"] == len(fx("rfps")["rfps"])
    assert store.one("SELECT COUNT(*) AS n FROM public_utilities")["n"] == 2
    assert store.one("SELECT COUNT(*) AS n FROM comms")["n"] == 4

    # second poll 40 ticks later: a rival's NEV halves, a macro price falls 20%, an RFP gains a bid, ranks change
    lb = fx("leaderboard")
    for r in lb["leaderboard"]:
        if r["company_id"] == "co_03":
            r["score"]["net_economic_value"] /= 2
            r["rank"] = 5
        elif r["company_id"] == "co_01":
            r["rank"] = 2
    p._handle("leaderboard", lb, 90)
    m = fx("market_macro")
    m["curves"]["orbital_compute"]["current_price"] = 496.0
    p._handle("macro", m, 100)
    r = fx("rfps")
    r["rfps"][0]["bid_count"] += 1
    p._handle("rfps", r, 100)
    p._handle("comms", fx("comms"), 100)  # same messages: deduped
    kinds = [t["kind"] for t in store.query("SELECT kind FROM triggers")]
    assert "rival_nev_drop" in kinds and "rank_change" in kinds
    assert kinds.count("price_move") == 1
    assert "rfp_bid_count_change" in kinds and "new_rfp" in kinds
    assert store.one("SELECT COUNT(*) AS n FROM comms")["n"] == 4
    sat = store.one("SELECT saturation FROM v_implied_world_supply WHERE market='orbital_compute' AND tick=100")["saturation"]
    assert abs(sat - (620 / 496 - 1) / 0.65) < 1e-9


def test_query_api(tmp_path):
    s, store, p = make(tmp_path)
    for name, ep in [("company_whoami", "whoami"), ("leaderboard", "leaderboard"), ("market_macro", "macro"),
                     ("market_orderbook", "orderbook"), ("rfps", "rfps"), ("p2p_listings", "listings"), ("comms", "comms")]:
        p._handle(ep, fx(name), 66)
    app = create_app(s, start_service=False)
    c = TestClient(app)
    for path in ("/api/health", "/api/overview", "/api/alerts", "/api/fleet", "/api/flights", "/api/markets/macro",
                 "/api/markets/orderbook", "/api/markets/trades", "/api/contracts", "/api/leaderboard", "/api/comms", "/api/log",
                 "/api/surveys", "/api/catalog", "/api/triggers", "/api/schema", "/api/series/finance", "/api/packets"):
        r = c.get(path)
        assert r.status_code == 200, (path, r.text)
    ov = c.get("/api/overview").json()
    assert ov["rank"] == 1 and ov["companies"] == 5
    assert ov["alerts"][0]["key"] == "stream_down"  # service not started: the top alert says so
    lb = c.get("/api/leaderboard").json()
    assert len(lb["latest"]) == 5 and lb["series"][0]["co_05"] == 4_000_000.0
    assert c.get("/api/nope").status_code == 404
    assert c.post("/api/sql", json={"sql": "SELECT COUNT(*) FROM rfps"}).json()["rows"][0][0] > 0
    assert c.post("/api/sql", json={"sql": "DELETE FROM rfps"}).status_code == 400
    assert c.post("/api/sql", json={"sql": "SELECT 1; DROP TABLE rfps"}).status_code == 400
    ob = c.get("/api/markets/orderbook", params={"node_id": "earth_cape_canaveral", "commodity": "lox"}).json()
    assert ob["series"] and ob["books"]

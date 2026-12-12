"""Endpoint contract tests: paths, status codes, field names and documented behaviours."""

from __future__ import annotations

from conftest import ADMIN, packets, receipts, register, step


def test_health_and_event(client):
    h = client.get("/v1/health").json()
    for k in ("status", "world_id", "tick", "default_match_ticks", "tick_ms", "paused", "registration_locked", "companies"):
        assert k in h
    assert h["tick_ms"] == 1000.0 and h["default_match_ticks"] == 10080
    e = client.get("/v1/event").json()
    assert e["starting_cash"] == 4_000_000.0 and e["sim_hours_per_tick"] == 8.64 and e["retention_window_ticks"] == 16
    assert "registration_mode" in e and e["site_password_enabled"] is False


def test_register_and_whoami(team):
    c, body, h = team
    assert body["token"].startswith("sr-") and body["starting_cash"] == 4_000_000.0
    assert body["home_spaceport_id"] == "earth_cape_canaveral"
    w = c.get("/v1/company/whoami", headers=h).json()
    assert w["cash_usd"] == 4_000_000.0 and w["net_economic_value"] == 4_000_000.0
    assert w["retention_window_ticks"] == 16
    hs = w["home_spaceport"]
    assert (hs["lat_deg"], hs["min_azimuth_deg"], hs["max_azimuth_deg"]) == (28.57, 35.0, 120.0)
    assert "stream_latest_seq" in w


def test_register_wrong_passcode(client):
    r = client.post("/v1/register", json={"name": "x", "passcode": "nope"})
    assert r.status_code == 403


def test_auth_errors(client):
    assert client.get("/v1/company/whoami").status_code == 401
    assert client.get("/v1/company/whoami", headers={"Authorization": "Bearer sr-bad"}).status_code == 401
    _, h = register(client)
    tok = h["Authorization"].split()[1]
    assert client.get("/v1/company/whoami", headers={"X-API-Key": tok}).status_code == 200
    assert client.get(f"/v1/company/whoami?token={tok}").status_code == 200


def test_two_plane_isolation(team):
    c, _, h = team
    assert c.get("/v1/admin/status", headers=h).status_code == 403
    assert c.get("/v1/spectator/snapshot", headers=h).status_code == 403
    assert c.get("/v1/broadcast/state", headers=h).status_code == 403
    assert c.get("/v1/admin/status").status_code == 401
    assert c.get("/v1/admin/status", headers=ADMIN).status_code == 200
    assert c.get("/v1/spectator/snapshot", headers={"Authorization": "Bearer sr-watch-dev"}).status_code == 200


def test_json_404(client):
    for path in ("/v1/nope", "/docs/nope", "/sdk/nope"):
        r = client.get(path)
        assert r.status_code == 404
        assert r.json()["error"] == "not_found" and r.json()["path"] == path and "hint" in r.json()


def test_docs_and_specs(client):
    for path in ("/SKILL.md", "/skill.md", "/llms.txt", "/docs/protocol", "/docs/actions", "/docs/physics",
                 "/docs/flight-vm", "/docs/protocol.md"):
        r = client.get(path)
        assert r.status_code == 200 and len(r.text) > 1000, path
    oa = client.get("/v1/openapi.json").json()
    assert oa["openapi"].startswith("3.1")
    assert "/v1/company/actions" in oa["paths"]
    sch = client.get("/v1/schema").json()
    assert len(sch["action_kinds"]) == 48
    assert client.get("/v1/docs").status_code == 200
    assert client.get("/swagger").status_code == 200 and client.get("/redoc").status_code == 200


def test_catalog(client):
    cat = client.get("/v1/catalog").json()
    for k in ("bodies", "commodities", "earth_spaceports", "modules", "nodes", "orbital_elements", "recipes"):
        assert k in cat
    assert len(cat["earth_spaceports"]) == 50 and len(cat["modules"]) == 27 and len(cat["commodities"]) == 18
    assert all("deposits" not in n and "quirks" not in n for n in cat["nodes"])
    assert client.get("/v1/world").status_code == 200 and client.get("/v1/public/catalog").status_code == 200


def test_public_market_endpoints(team):
    c, _, h = team
    m = c.get("/v1/market/macro").json()
    assert m["beamed_energy_usd_per_mwh"] == 480.0 and m["orbital_compute_usd_per_pflop_tick"] == 620.0
    assert m["clearing_fee_bps"] == 50 and m["batch_clearing_interval_ticks"] == 1
    ob = c.get("/v1/market/orderbook?node_id=llo_depot&commodity=lox").json()
    assert {"tick", "orders", "recent_trades"} <= set(ob)
    assert c.get("/v1/p2p/orderbook").status_code == 200
    r = c.get("/v1/rfps").json()
    assert {"tick", "rfps", "consortiums", "public_utilities"} <= set(r)
    assert {"tick", "listings"} <= set(c.get("/v1/p2p/listings").json())
    assert {"tick", "contracts"} <= set(c.get("/v1/p2p/contracts", headers=h).json())
    assert c.get("/v1/p2p/contracts").status_code == 401
    assert {"tick", "messages"} <= set(c.get("/v1/comms?since_tick=0").json())
    lb = c.get("/v1/leaderboard", headers=h).json()
    assert lb["rankings"][0]["rank"] == 1 and lb["leaderboard"][0]["score"]["cash_usd"] == 4_000_000.0
    lb_anon = c.get("/v1/leaderboard").json()
    assert lb_anon["leaderboard"][0]["score"]["cash_usd"] is None
    assert c.get("/metrics").status_code == 200
    assert "spacerace_tick" in c.get("/metrics", headers={"Accept": "text/plain"}).text


def test_actions_validation(team):
    c, _, h = team
    ok = {"kind": "send_comms", "topic": "t", "body": "b"}
    assert c.post("/v1/company/actions", headers=h, json={"actions": [ok]}).status_code == 200
    r = c.post("/v1/company/actions", headers=h, json={"actions": [dict(ok, extra=1)]})
    assert r.status_code == 400 and r.json()["error"] == "bad_request"
    assert c.post("/v1/company/actions", headers=h, json={"actions": [{"kind": "warp_drive"}]}).status_code == 400
    assert c.post("/v1/company/actions", headers=h, json={"actions": [ok] * 65}).status_code == 400
    assert c.post("/v1/company/actions", headers=h, json={"actions": []}).status_code == 400
    r = c.post("/v1/company/actions", headers=h,
               json={"actions": [{"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 500.5}]})
    assert r.status_code == 400
    # 64 per tick cap: 1 queued already + 64 -> 429
    r = c.post("/v1/company/actions", headers=h, json={"actions": [ok] * 64})
    assert r.status_code == 429 and r.headers["Retry-After"] == "1"


def test_idempotency(team):
    c, _, h = team
    body = {"idempotency_key": "smoke-idempotency-01",
            "actions": [{"kind": "set_peering_policy", "max_auto_relay_fee": 500, "max_auto_pad_fee": 25000}]}
    r1 = c.post("/v1/company/actions", headers=h, json=body).json()
    r2 = c.post("/v1/company/actions", headers=h, json=body).json()
    assert (r1["queued"], r1["deduplicated"]) == (1, False)
    assert (r2["queued"], r2["deduplicated"]) == (0, True)
    step(c)
    assert len([r for r in receipts(c, h) if r["kind"] == "set_peering_policy"]) == 1


def test_fuel_flow_and_receipts(team):
    c, _, h = team
    r = c.post("/v1/company/actions", headers=h, json={"idempotency_key": "boot-01-fuel-starter", "actions": [
        {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 415.0},
        {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": 91.0},
        {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 16.0},
        {"kind": "refuel_assembly", "assembly_id": "asm_starter_lifter_1", "lox_tonnes": 414.1, "lch4_tonnes": 90.2, "lh2_tonnes": 15.8}]})
    assert r.json() == {"ok": True, "company_id": r.json()["company_id"], "queued": 4, "deduplicated": False, "execute_tick": 1}
    # nothing executes before the tick boundary
    assert receipts(c, h) == []
    step(c)
    rs = receipts(c, h)
    assert len(rs) == 4 and all(x["ok"] for x in rs), rs
    kinds = [p["kind"] for p in packets(c, h)]
    assert kinds[-1] == "telemetry_pulse"
    tp = packets(c, h)[-1]["data"]
    for k in ("tick", "cash", "credit_debt", "home_spaceport_id", "home_weather", "in_transit_count", "command_queue_len", "assemblies"):
        assert k in tp
    assert tp["assemblies"][0]["fuel_t"] > 500


def test_failed_action_receipt(team):
    c, _, h = team
    c.post("/v1/company/actions", headers=h, json={"actions": [
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return"}]})
    step(c)
    rs = receipts(c, h)
    assert rs[0]["ok"] is False and "launch_azimuth_deg" in rs[0]["summary"]


def test_snapshot_metering(team):
    c, _, h = team
    fees = [c.get("/v1/company/telemetry", headers=h).json()["dsn_fee_charged_usd"] for _ in range(4)]
    assert fees[:2] == [0.0, 0.0] and fees[2] == 150.0 and fees[3] == 300.0
    s1 = c.get("/v1/company/state", headers=h).json()
    s2 = c.get("/v1/company/state", headers=h)
    assert s1["dsn_fee_charged_usd"] == 0.0 and s2.json()["dsn_fee_charged_usd"] == 2500.0
    assert s2.headers["X-DSN-Fee-USD"] == "2500.00"
    for k in ("geo_scans", "recent_flights", "recent_action_results", "private_events", "dm_inbox"):
        assert s1[k] == []
    for k in ("assemblies", "blueprints", "cash_usd", "company_id", "credit_debt", "earth_pads", "flight_programs",
              "inventories", "site_programs", "tick"):
        assert k in s1


def test_events_feed(team):
    c, _, h = team
    c.post("/v1/company/actions", headers=h, json={"actions": [{"kind": "draw_credit", "amount": 100000}]})
    step(c)
    ev = c.get("/v1/company/events?since_tick=0", headers=h).json()
    assert {"tick", "events", "action_results", "flight_playbacks", "geo_scans"} <= set(ev)
    assert ev["action_results"][0]["ok"] is True


def test_ws_ticket(team):
    c, body, h = team
    t = c.post("/v1/company/ws-ticket", headers=h).json()
    assert t["ok"] and t["ticket"].startswith("wst-") and t["expires_in_seconds"] == 60
    assert t["scope"] == f"team:{body['company_id']}"


def test_dm_and_comms(client):
    a, ha = register(client, "A")
    b, hb = register(client, "B")
    client.post("/v1/company/actions", headers=ha, json={"actions": [
        {"kind": "send_comms", "topic": "llo_lox_supply", "body": "hi", "recipient_id": b["company_id"]},
        {"kind": "send_comms", "topic": "public", "body": "hello all"}]})
    step(client)
    dm = [p for p in packets(client, hb) if p["kind"] == "dm_received"]
    assert dm and dm[0]["data"]["sender_id"] == a["company_id"] and dm[0]["data"]["topic"] == "llo_lox_supply"
    msgs = client.get("/v1/comms").json()["messages"]
    assert any(m["body"] == "hello all" for m in msgs)


def test_orderbook_clearing(client):
    a, ha = register(client, "Seller")
    b, hb = register(client, "Buyer")
    node = "earth_cape_canaveral"
    client.post("/v1/company/actions", headers=ha, json={"actions": [
        {"kind": "spot_trade", "node_id": node, "commodity": "lox", "delta_tonnes": 50}]})
    step(client)
    client.post("/v1/company/actions", headers=ha, json={"actions": [
        {"kind": "post_market_order", "node_id": node, "commodity": "lox", "side": "sell", "limit_price": 200, "quantity": 30}]})
    client.post("/v1/company/actions", headers=hb, json={"actions": [
        {"kind": "post_market_order", "node_id": node, "commodity": "lox", "side": "buy", "limit_price": 260, "quantity": 20}]})
    step(client)
    fills = [p["data"] for p in packets(client, hb) if p["kind"] == "order_fill"]
    assert fills and fills[0]["quantity"] == 20 and fills[0]["buyer_id"] == b["company_id"]
    assert 200 <= fills[0]["price"] <= 260
    tape = client.get(f"/v1/market/orderbook?node_id={node}&commodity=lox").json()
    assert tape["recent_trades"] and tape["asks"][0]["remaining"] == 10


def test_rfp_bid_sealed(team):
    c, body, h = team
    r = c.post("/v1/admin/rfp", headers=ADMIN).json()["rfp"]
    ask = round(r["ceiling_usd"] * 0.8, 2)
    c.post("/v1/company/actions", headers=h, json={"actions": [{"kind": "submit_rfp_bid", "rfp_id": r["rfp_id"], "ask_payout": ask}]})
    step(c)
    mine = [x for x in c.get("/v1/rfps", headers=h).json()["rfps"] if x["rfp_id"] == r["rfp_id"]][0]
    anon = [x for x in c.get("/v1/rfps").json()["rfps"] if x["rfp_id"] == r["rfp_id"]][0]
    assert mine["my_bid"]["ask_payout"] == ask and mine["bid_count"] == 1
    assert anon["my_bid"] is None and "bids" not in anon
    w = c.get("/v1/company/whoami", headers=h).json()
    assert abs(w["cash_usd"] - (4_000_000 - 0.1 * ask)) < 1e-3

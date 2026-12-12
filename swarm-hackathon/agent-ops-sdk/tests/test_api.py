"""HTTP API smoke test (runtime loops off, mock provider)."""
from fastapi.testclient import TestClient

from agent_ops.app import create_app


def test_api_endpoints(make_engine):
    e = make_engine()
    app = create_app(e.s, engine=e)
    with TestClient(app) as c:
        assert c.get("/api/health").json()["provider"] == "mock"
        st = c.get("/api/status").json()
        assert st["queue"]["concurrency"] == 1 and len(st["agents"]) == 9
        r = c.post("/api/ideas", json={"author": "ann", "text": "Sell rideshare seats on our next launch"})
        assert r.status_code == 200
        cards = c.get("/cards").json()["cards"]             # spec s9 path without /api
        assert cards and cards[0]["kind"] == "plan_request"
        cid = cards[0]["card_id"]
        assert c.post(f"/api/cards/{cid}/reject", json={"actor": "ann", "note": "dup"}).json()["status"] == "rejected"
        assert c.post(f"/api/cards/{cid}/reject", json={"actor": "ann"}).status_code == 409
        assert c.post("/api/cards/nope/approve", json={"actor": "ann"}).status_code == 404
        assert c.get("/api/approvals").json()[0]["action"] == "reject"
        so = c.post("/api/standing-orders", json={"name": "cancel stale orders", "allowed_kinds": ["cancel_market_order"],
                                                  "created_by": "ann"})
        assert so.status_code == 200
        assert c.post("/api/standing-orders", json={"name": "bad", "allowed_kinds": ["fly"], "created_by": "a"}).status_code == 422
        assert c.get("/api/ledger").json()["totals"]["calls"] == 0
        assert c.post("/api/budget/manual", json={"line": "build_phase", "usd": 12.5, "actor": "ann"}).status_code == 200
        assert c.get("/api/ledger").json()["budget"]["manual_usd"] == 12.5
        assert c.get("/api/threads").status_code == 200
        assert "launch_transit" in c.get("/api/schema/actions").json()["kinds"]
        with c.websocket_connect("/api/live") as ws:
            assert ws.receive_json()["topic"] == "hello"

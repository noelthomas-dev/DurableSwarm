"""Shared fixtures: an app with the tick loop paused (ticks advance only via /v1/admin/step) and no bots,
so every test is deterministic."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server_impl.app.main import create_app
from server_impl.config import Settings

ADMIN = {"Authorization": "Bearer admin-dev-token"}


def make_settings(tmp_path, **kw) -> Settings:
    base = dict(start_paused=True, bots=False, data_dir=str(tmp_path / "data"), rate_limit_rps=1000.0, rate_limit_burst=1000.0)
    base.update(kw)
    return Settings(**base)


@pytest.fixture
def client(tmp_path):
    app = create_app(make_settings(tmp_path))
    with TestClient(app) as c:
        yield c


def register(c, name="Test Team"):
    r = c.post("/v1/register", json={"name": name, "email": "t@example.com", "members": ["a", "b"], "passcode": "spacerace"})
    assert r.status_code == 200, r.text
    body = r.json()
    return body, {"Authorization": f"Bearer {body['token']}"}


@pytest.fixture
def team(client):
    body, headers = register(client)
    return client, body, headers


def step(c, n=1):
    r = c.post("/v1/admin/step", headers=ADMIN, json={"ticks": n})
    assert r.status_code == 200, r.text
    return r.json()


def packets(c, headers, after=0):
    return c.get(f"/v1/company/stream?after_seq={after}&limit=1000", headers=headers).json()["packets"]


def receipts(c, headers):
    return [p["data"] for p in packets(c, headers) if p["kind"] == "action_receipt"]

"""Team SDK: the sanctioned way for agents/scripts to read game state and request actions.

RULES
  * NEVER call the match server's /v1/company/actions (or any action endpoint) directly. Only the team controller
    sends game actions; it matches receipts FIFO, so a stray action corrupts its bookkeeping. Use enqueue_action().
  * NEVER call the match server's test stands directly. Every run costs real money. Use run_cached_flight_test().

Config (env): MC_URL (http://localhost:8200), CONTROLLER_URL (http://localhost:8410), CONTROLLER_HTTP_TOKEN,
PROXY_URL (http://localhost:8422). Deps: stdlib + httpx.
"""
from __future__ import annotations

import os
import time
import uuid

import httpx

MC_URL = os.environ.get("MC_URL", "http://localhost:8200").rstrip("/")
CONTROLLER_URL = os.environ.get("CONTROLLER_URL", "http://localhost:8410").rstrip("/")
CONTROLLER_HTTP_TOKEN = os.environ.get("CONTROLLER_HTTP_TOKEN", "")
PROXY_URL = os.environ.get("PROXY_URL", "http://localhost:8422").rstrip("/")

TERMINAL = {"done", "failed", "rejected"}


def _get(url: str, **kw):
    r = httpx.get(url, timeout=kw.pop("timeout", 15.0), **kw)
    r.raise_for_status()
    return r.json()


def get_latest_state() -> dict:
    """Current game overview from mission-control (read-only, GET /api/overview)."""
    return _get(f"{MC_URL}/api/overview")


def query(sql: str) -> list[dict]:
    """Run one read-only SELECT/WITH against mission-control's database; returns a list of row dicts."""
    r = httpx.post(f"{MC_URL}/api/sql", json={"sql": sql}, timeout=30.0)
    r.raise_for_status()
    d = r.json()
    return [dict(zip(d["columns"], row)) for row in d["rows"]]


def enqueue_action(actions: list[dict], plan_id: str | None = None, approved_by: str = "captain") -> dict:
    """Submit an approved one-step plan to the controller (POST /v1/plans), same shape as playbook/plan.sh.

    This is the ONLY way to send game actions. Never call the match server's /v1/company/actions directly.
    plan_id is the idempotency root: reusing one returns {"duplicate": true} and sends nothing. Auto-generated if None.
    Returns the controller reply (e.g. {"ok": true, "plan_id": ..., "status": "queued"}); raises on HTTP errors.
    """
    if not isinstance(actions, list) or not actions:
        raise ValueError("actions must be a non-empty list of dicts")
    for i, a in enumerate(actions):
        if not isinstance(a, dict) or "kind" not in a:
            raise ValueError(f"action {i} must be a dict with a 'kind' key: {a!r}")
    if not CONTROLLER_HTTP_TOKEN:
        raise RuntimeError("CONTROLLER_HTTP_TOKEN is not set")
    plan_id = plan_id or f"sdk-{int(time.time())}-{uuid.uuid4().hex[:6]}"
    body = {"plan_id": plan_id, "mission_id": "ops", "approval": {"required": True, "approved_by": approved_by},
            "steps": [{"step_name": "do", "target_tick": None, "preconditions": [], "actions": actions,
                       "confirm": {"packet": "action_receipt", "ok": True}}]}
    r = httpx.post(f"{CONTROLLER_URL}/v1/plans", json=body, timeout=15.0,
                   headers={"Authorization": f"Bearer {CONTROLLER_HTTP_TOKEN}"})
    if r.status_code >= 500 or r.status_code in (401, 404):
        r.raise_for_status()
    return {**r.json(), "http": r.status_code}  # 202 queued, 400 rejected (body has "error")


def wait_for_plan(plan_id: str, timeout_s: float = 120) -> dict:
    """Poll the controller (GET /v1/plans/<id>) until the plan is done/failed/rejected; return the final description.

    On timeout returns the last seen description with "timed_out": True (the plan may still finish later).
    """
    deadline = time.monotonic() + timeout_s
    last: dict = {"plan_id": plan_id, "status": "unknown"}
    while True:
        r = httpx.get(f"{CONTROLLER_URL}/v1/plans/{plan_id}", timeout=15.0)
        if r.status_code == 200:
            last = r.json()
            if last.get("status") in TERMINAL:
                return last
        elif r.status_code != 404:  # 404 = not visible yet, keep polling
            r.raise_for_status()
        if time.monotonic() >= deadline:
            return {**last, "timed_out": True}
        time.sleep(1.0)


_FLIGHT_FIELDS = ("tick", "flight_id", "phase", "outcome", "diagnostic", "peak_q_pa", "achieved_periapsis_m",
                  "achieved_apoapsis_m", "booster_recovered", "booster_touchdown_ms", "booster_pad_error_m")


def flight_digest(n: int = 3) -> list[dict]:
    """Latest n flights (newest first) trimmed to the useful fields; peri/apo also given in km."""
    out = []
    for f in _get(f"{MC_URL}/api/flights", params={"limit": n}).get("flights", [])[:n]:
        d = {k: f.get(k) for k in _FLIGHT_FIELDS}
        d["peri_km"] = None if f.get("achieved_periapsis_m") is None else round(f["achieved_periapsis_m"] / 1000, 1)
        d["apo_km"] = None if f.get("achieved_apoapsis_m") is None else round(f["achieved_apoapsis_m"] / 1000, 1)
        out.append(d)
    return out


def run_cached_flight_test(body: dict, caller: str) -> dict:
    """Run a flight test stand via the team proxy (cached, rate-limited). Same body as the real stand API.

    Never call the match server's test stand directly; each run is $2,000. Returns the response JSON plus
    "_cache" ("HIT"/"MISS"), "_cost_usd" and "_http". A repeat of an identical body is free. No automatic retry.
    """
    r = httpx.post(f"{PROXY_URL}/v1/company/test-stand/flight", json=body, headers={"X-Caller": caller}, timeout=180.0)
    try:
        d = r.json()
    except ValueError:
        d = {"raw": r.text[:2000]}
    d["_cache"] = r.headers.get("x-cache")
    d["_cost_usd"] = r.headers.get("x-cost-usd")
    d["_http"] = r.status_code
    return d


if __name__ == "__main__":
    print(sorted(get_latest_state().keys()))

"""Test-stand proxy: caches and rate-limits POST /v1/company/test-stand/{flight,autonomy}.

Every forwarded call costs real game money ($2,000 flight / $750 autonomy). This service forwards at most once per
distinct request body, never retries, enforces 2 concurrent runs and 16 runs per 10 ticks, and logs all spend.
"""
import asyncio
import hashlib
import json
import os
import sqlite3
import threading
import time

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

API_URL = os.environ.get("SPACERACE_API_URL", "https://space-race.durableintel.com").rstrip("/")
TOKEN = os.environ.get("SPACERACE_API_TOKEN", "")
DB_PATH = os.environ.get("PROXY_DB", "/data/proxy.db")
MAX_CONCURRENT = int(os.environ.get("PROXY_MAX_CONCURRENT", "2"))
MAX_PER_WINDOW = int(os.environ.get("PROXY_MAX_PER_WINDOW", "16"))
WINDOW_TICKS = int(os.environ.get("PROXY_WINDOW_TICKS", "10"))
TICK_TTL_S = 2.0
FORWARD_TIMEOUT_S = 120.0
PRICE = {"flight": 2000.0, "autonomy": 750.0}

app = FastAPI(title="test-stand-proxy")
_db_lock = threading.Lock()
_sem: asyncio.Semaphore | None = None
_window_lock: asyncio.Lock | None = None
_key_locks: dict[str, asyncio.Lock] = {}
_inflight = 0  # forwards admitted but not yet logged (counted against the window)
_tick_cache = (0.0, 0)


def _conn() -> sqlite3.Connection:
    d = os.path.dirname(DB_PATH)
    if d:
        os.makedirs(d, exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS hitl_cache(key TEXT PRIMARY KEY, endpoint TEXT, body_json TEXT, response_json TEXT,
        status INTEGER, created_at REAL, caller TEXT);
    CREATE TABLE IF NOT EXISTS spend_log(at REAL, tick INTEGER, caller TEXT, endpoint TEXT, key TEXT, status INTEGER,
        fee_usd REAL);
    CREATE TABLE IF NOT EXISTS cache_hits(at REAL, caller TEXT, endpoint TEXT, key TEXT, saved_usd REAL);
    """)
    return c


DB = _conn()


def q(sql: str, args: tuple = (), write: bool = False):
    with _db_lock:
        cur = DB.execute(sql, args)
        rows = cur.fetchall()
        if write:
            DB.commit()
        return rows


def _norm(v):
    if isinstance(v, str):
        if "\n" in v or "\r" in v:
            return "\n".join(l.rstrip() for l in v.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
        return v
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_norm(x) for x in v]
    return v


def cache_key(endpoint: str, body) -> str:
    canon = json.dumps(_norm(body), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(f"{endpoint}\n{canon}".encode()).hexdigest()


@app.on_event("startup")
async def _startup():
    global _sem, _window_lock
    _sem = asyncio.Semaphore(MAX_CONCURRENT)
    _window_lock = asyncio.Lock()


async def current_tick(client: httpx.AsyncClient) -> int:
    global _tick_cache
    at, tick = _tick_cache
    if time.monotonic() - at < TICK_TTL_S:
        return tick
    r = await client.get(f"{API_URL}/v1/health", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10.0)
    r.raise_for_status()
    tick = int(r.json()["tick"])
    _tick_cache = (time.monotonic(), tick)
    return tick


def _fee(resp, status: int, endpoint: str) -> float:
    if isinstance(resp, dict):
        for k in ("fee_charged_usd", "fee"):
            if isinstance(resp.get(k), (int, float)):
                return float(resp[k])
    return PRICE[endpoint] if 200 <= status < 300 else 0.0


async def handle(endpoint: str, request: Request, caller: str):
    global _inflight
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)
    key = cache_key(endpoint, body)

    def hit():
        row = q("SELECT response_json FROM hitl_cache WHERE key=?", (key,))
        if not row:
            return None
        q("INSERT INTO cache_hits VALUES(?,?,?,?,?)", (time.time(), caller, endpoint, key, PRICE[endpoint]), True)
        return JSONResponse(json.loads(row[0][0]), headers={"X-Cache": "HIT", "X-Cost-USD": "0", "X-Cache-Key": key})

    if (r := hit()):
        return r
    lock = _key_locks.setdefault(key, asyncio.Lock())
    async with lock:  # identical concurrent requests: the 2nd waits, then hits the cache
        if (r := hit()):
            return r
        async with _sem:
            async with httpx.AsyncClient() as client:
                async with _window_lock:
                    try:
                        tick = await current_tick(client)
                    except Exception as exc:
                        return JSONResponse({"error": f"cannot read current tick, not forwarding: {exc!r}"}, 503)
                    ticks = [t for (t,) in q("SELECT tick FROM spend_log WHERE tick > ? ORDER BY tick", (tick - WINDOW_TICKS,))]
                    if len(ticks) + _inflight >= MAX_PER_WINDOW:
                        retry = max(1, (ticks[0] + WINDOW_TICKS - tick) if ticks else 1)
                        return JSONResponse({"error": "window_full", "retry_after_ticks": retry}, 429,
                                            headers={"X-Cache": "MISS"})
                    _inflight += 1
                try:
                    # single attempt, never retried
                    r = await client.post(f"{API_URL}/v1/company/test-stand/{endpoint}", json=body,
                                          headers={"Authorization": f"Bearer {TOKEN}"}, timeout=FORWARD_TIMEOUT_S)
                except httpx.TimeoutException:
                    q("INSERT INTO spend_log VALUES(?,?,?,?,?,?,?)", (time.time(), tick, caller, endpoint, key, 504, 0.0), True)
                    return JSONResponse({"error": "upstream_timeout", "note": "charge unknown, NOT retried, NOT cached"}, 504)
                except Exception as exc:
                    q("INSERT INTO spend_log VALUES(?,?,?,?,?,?,?)", (time.time(), tick, caller, endpoint, key, 502, 0.0), True)
                    return JSONResponse({"error": "upstream_error", "detail": repr(exc), "note": "NOT retried"}, 502)
                finally:
                    _inflight -= 1
            try:
                resp = r.json()
            except ValueError:
                resp = {"raw": r.text[:2000]}
            ok = 200 <= r.status_code < 300
            fee = _fee(resp, r.status_code, endpoint)
            q("INSERT INTO spend_log VALUES(?,?,?,?,?,?,?)", (time.time(), tick, caller, endpoint, key, r.status_code, fee), True)
            if ok:
                q("INSERT OR REPLACE INTO hitl_cache VALUES(?,?,?,?,?,?,?)",
                  (key, endpoint, json.dumps(body, sort_keys=True), json.dumps(resp), r.status_code, time.time(), caller), True)
            return JSONResponse(resp, r.status_code, headers={"X-Cache": "MISS", "X-Cost-USD": str(fee), "X-Cache-Key": key})


@app.post("/v1/company/test-stand/flight")
async def flight(request: Request, x_caller: str = Header("unknown")):
    return await handle("flight", request, x_caller)


@app.post("/v1/company/test-stand/autonomy")
async def autonomy(request: Request, x_caller: str = Header("unknown")):
    return await handle("autonomy", request, x_caller)


@app.get("/stats")
def stats():
    out = {"calls": 0, "forwarded": 0, "cache_hits": 0, "dollars_spent": 0.0, "dollars_saved": 0.0, "per_caller": {}}

    def pc(c):
        return out["per_caller"].setdefault(c, {"forwarded": 0, "cache_hits": 0, "dollars_spent": 0.0, "dollars_saved": 0.0})

    for caller, n, spent in q("SELECT caller, COUNT(*), COALESCE(SUM(fee_usd),0) FROM spend_log GROUP BY caller"):
        out["forwarded"] += n
        out["dollars_spent"] += spent
        pc(caller).update(forwarded=n, dollars_spent=spent)
    for caller, n, saved in q("SELECT caller, COUNT(*), COALESCE(SUM(saved_usd),0) FROM cache_hits GROUP BY caller"):
        out["cache_hits"] += n
        out["dollars_saved"] += saved
        pc(caller).update(cache_hits=n, dollars_saved=saved)
    out["calls"] = out["forwarded"] + out["cache_hits"]
    return out


@app.get("/healthz")
def healthz():
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PROXY_PORT", "8420")))

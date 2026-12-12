"""Thin async HTTP client for the match server with the documented safe-retry policy
(docs_protocol s2: 0.35 -> 0.8 -> 1.6 s on 429/502/503/504/connection reset; only for GETs and ws-ticket)."""

from __future__ import annotations

import asyncio
import time

import httpx

from .config import Settings

RETRY_STATUS = {429, 502, 503, 504}
BACKOFF = (0.35, 0.8, 1.6)


class ApiError(Exception):
    def __init__(self, status: int, body: str, path: str):
        super().__init__(f"{path} -> HTTP {status}: {body[:300]}")
        self.status, self.body, self.path = status, body, path


class GameClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.s = settings
        self.http = httpx.AsyncClient(base_url=settings.api_url, timeout=httpx.Timeout(15.0, connect=5.0),
                                      transport=transport, headers={"Accept-Encoding": "gzip"})
        self.calls = 0
        self.errors = 0
        self.last_latency_ms: float | None = None

    async def close(self) -> None:
        await self.http.aclose()

    def _headers(self, auth: bool) -> dict:
        # always send the team token: with site_password_enabled (docs_protocol 1.2) every public GET except
        # /v1/health returns 401 without it, and a Bearer on a public route is harmless
        return self.s.headers()

    async def get(self, path: str, params: dict | None = None, auth: bool = True, retries: bool = True) -> dict:
        return await self._req("GET", path, params=params, auth=auth, retries=retries)

    async def ws_ticket(self) -> str:
        body = await self._req("POST", "/v1/company/ws-ticket", auth=True, retries=True)
        return body["ticket"]

    async def _req(self, method: str, path: str, params: dict | None = None, json: dict | None = None,
                   auth: bool = True, retries: bool = True) -> dict:
        attempts = (0.0,) + (BACKOFF if retries else ())
        last: Exception | None = None
        for i, delay in enumerate(attempts):
            if delay:
                await asyncio.sleep(delay)
            t0 = time.perf_counter()
            try:
                self.calls += 1
                r = await self.http.request(method, path, params=params, json=json, headers=self._headers(auth))
                self.last_latency_ms = (time.perf_counter() - t0) * 1000
            except (httpx.TransportError,) as exc:
                self.errors += 1
                last = exc
                continue
            if r.status_code in RETRY_STATUS and i < len(attempts) - 1:
                self.errors += 1
                last = ApiError(r.status_code, r.text, path)
                ra = r.headers.get("Retry-After")
                if ra:
                    try:
                        await asyncio.sleep(min(float(ra), 5.0))
                    except ValueError:
                        pass
                continue
            if r.status_code >= 400:
                self.errors += 1
                raise ApiError(r.status_code, r.text, path)
            return r.json()
        raise last or RuntimeError(f"{method} {path} failed")


async def register(settings: Settings, name: str, passcode: str | None = None, members: list[str] | None = None) -> dict:
    """POST /v1/register. Never retried (docs_protocol s2: register is not idempotent)."""
    async with httpx.AsyncClient(base_url=settings.api_url, timeout=20.0) as http:
        body = {"name": name, "passcode": passcode if passcode is not None else settings.passcode}
        if members:
            body["members"] = members
        r = await http.post("/v1/register", json=body)
        if r.status_code >= 400:
            raise ApiError(r.status_code, r.text, "/v1/register")
        return r.json()

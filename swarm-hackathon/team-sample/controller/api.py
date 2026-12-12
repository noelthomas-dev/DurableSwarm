"""Thin Space Race REST client with the retry rules from docs_protocol s2.

Safe to retry (0.35 s -> 0.8 s -> 1.6 s on 429/502/503/504/connection reset): every GET, POST /ws-ticket, and
POST /actions WITH an idempotency_key. Never retried: /register, the metered test stands, actions without a key.
"""
from __future__ import annotations

import time

import httpx

RETRY_STATUS = {429, 502, 503, 504}
DELAYS = (0.35, 0.8, 1.6)


class ApiError(Exception):
    def __init__(self, status: int, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status = status
        self.body = body


class Api:
    def __init__(self, base_url: str, token: str, timeout: float = 20.0, client: httpx.Client | None = None):
        self.base = base_url.rstrip("/")
        self.token = token
        self.key_ns = ""   # set by the daemon from its DB (see Daemon.__init__)
        self.c = client or httpx.Client(base_url=self.base, timeout=timeout, headers={
            "Authorization": f"Bearer {token}", "X-Spacerace-Source": "daemon", "Accept-Encoding": "gzip"})

    # -- plumbing
    def _send(self, method: str, path: str, *, retry: bool, **kw):
        last = None
        for attempt in range(len(DELAYS) + 1):
            try:
                r = self.c.request(method, path, **kw)
            except (httpx.TransportError,) as exc:
                last = exc
                if retry and attempt < len(DELAYS):
                    time.sleep(DELAYS[attempt])
                    continue
                raise
            if retry and r.status_code in RETRY_STATUS and attempt < len(DELAYS):
                wait = DELAYS[attempt]
                try:
                    wait = max(wait, float(r.headers.get("Retry-After", 0)))
                except ValueError:
                    pass
                time.sleep(wait)
                continue
            try:
                body = r.json()
            except ValueError:
                body = r.text
            if r.status_code >= 400:
                raise ApiError(r.status_code, body)
            return body
        raise last or ApiError(0, "retries exhausted")

    def get(self, path: str, **params):
        return self._send("GET", path, retry=True, params=params or None)

    # -- documented endpoints
    def health(self):
        return self.get("/v1/health")

    def whoami(self):
        return self.get("/v1/company/whoami")

    def catalog(self):
        from controller.catalog_compat import normalize_catalog   # real-server catalog -> controller shape
        return normalize_catalog(self.get("/v1/catalog"))

    def ws_ticket(self) -> str:
        return self._send("POST", "/v1/company/ws-ticket", retry=True)["ticket"]

    def stream(self, after_seq: int, limit: int = 1000):
        return self.get("/v1/company/stream", after_seq=after_seq, limit=limit)

    def telemetry_compact(self):
        return self.get("/v1/company/telemetry")

    def macro(self):
        return self.get("/v1/market/macro")

    def orderbook(self, node_id: str | None = None, commodity: str | None = None):
        params = {k: v for k, v in (("node_id", node_id), ("commodity", commodity)) if v}
        return self.get("/v1/market/orderbook", **params)

    def rfps(self):
        return self.get("/v1/rfps")

    def actions(self, idempotency_key: str, actions: list[dict]) -> dict:
        if not idempotency_key:
            raise ValueError("the controller never sends actions without an idempotency_key")
        if self.key_ns:   # per-DB namespace: a fresh controller DB on a company that already used our keys
            idempotency_key = f"{self.key_ns}:{idempotency_key}"   # would otherwise be deduplicated forever
        return self._send("POST", "/v1/company/actions", retry=True,
                          json={"idempotency_key": idempotency_key, "actions": actions})

    def flight_stand(self, body: dict) -> dict:
        """$2,000. NOT retried (a transport reset after receipt could double-charge)."""
        return self._send("POST", "/v1/company/test-stand/flight", retry=False, json=body, timeout=120.0)

    def autonomy_stand(self, body: dict) -> dict:
        """$750. NOT retried."""
        return self._send("POST", "/v1/company/test-stand/autonomy", retry=False, json=body, timeout=120.0)

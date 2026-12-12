"""mission-control client. Agents read game data ONLY through mission-control (read-only POST /api/sql and the
`triggers` table); agent-ops never polls the match server for data (DSN metering, spec s2)."""
from __future__ import annotations

import time

import httpx


class MissionControl:
    def __init__(self, base_url: str, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(timeout=timeout)
        self.last_ok: float | None = None
        self.last_error: str | None = None

    async def sql(self, sql: str, params: list | tuple = (), limit: int = 1000) -> list[dict]:
        try:
            r = await self.client.post(f"{self.base_url}/api/sql",
                                       json={"sql": sql, "params": list(params), "limit": limit})
            r.raise_for_status()
            d = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"[:300]
            raise
        self.last_ok = time.time()
        self.last_error = None
        cols = d.get("columns", [])
        return [dict(zip(cols, row)) for row in d.get("rows", [])]

    async def one(self, sql: str, params=()) -> dict | None:
        rows = await self.sql(sql, params, limit=1)
        return rows[0] if rows else None

    async def tick(self) -> int | None:
        row = await self.one("SELECT tick FROM v_now")
        return int(row["tick"]) if row and row.get("tick") is not None else None

    async def health(self) -> dict:
        r = await self.client.get(f"{self.base_url}/api/health")
        r.raise_for_status()
        return r.json()

    async def triggers_after(self, after_id: int, limit: int = 500) -> list[dict]:
        return await self.sql("SELECT id, tick, kind, ref, severity, summary FROM triggers WHERE id > ? "
                              "ORDER BY id LIMIT ?", (after_id, limit), limit=limit)

    async def aclose(self):
        await self.client.aclose()

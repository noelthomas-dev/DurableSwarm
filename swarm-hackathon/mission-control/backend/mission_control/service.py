"""Wires store + client + ingestor + pollers + bus into one runnable service."""

from __future__ import annotations

import asyncio
import logging

from .bus import Bus
from .client import GameClient
from .config import Settings
from .db import Store
from .ingestor import DsnGuard, StreamIngestor
from .persist import PacketWriter
from .pollers import Pollers

log = logging.getLogger("mission_control")


class Service:
    def __init__(self, settings: Settings, store: Store | None = None, bus: Bus | None = None):
        self.s = settings
        self.store = store or Store(settings.db_path)
        self.bus = bus or Bus()
        self.client = GameClient(settings)
        self.writer = PacketWriter(self.store)
        who = self.store.kv_get("whoami") or {}
        self.writer.company_id = who.get("company_id")
        self.dsn = DsnGuard(settings, self.store, self.client, self.bus)
        self.ingestor = StreamIngestor(settings, self.store, self.client, self.bus, self.writer, self.dsn)
        self.pollers = Pollers(settings, self.store, self.client, self.bus, tick_source=lambda: self.ingestor.last_tick,
                               on_company=self._on_company)
        self.tasks: list[asyncio.Task] = []

    def _on_company(self, company_id: str) -> None:
        self.writer.company_id = company_id

    async def start(self) -> None:
        if not self.s.token:
            log.error("No SPACERACE_API_TOKEN (or token file %s): stream ingestion disabled; public pollers only", self.s.token_file)
        if self.s.ingest and self.s.token:
            self.tasks.append(asyncio.create_task(self.ingestor.run(), name="ingestor"))
        if self.s.poll:
            if not self.s.token:
                self.s.polls = [p for p in self.s.polls if not p.auth or p.name in ("leaderboard", "rfps")]
            self.tasks.append(asyncio.create_task(self.pollers.run(), name="pollers"))
        self.tasks.append(asyncio.create_task(self._heartbeat(), name="heartbeat"))

    async def _heartbeat(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            try:
                h = self.health()
                self.bus.publish("ingestor", health=h["ingestor"])
                self.store.kv_set("ingestor_health", h["ingestor"])
            except Exception as exc:  # never let the heartbeat die
                log.warning("heartbeat: %s", exc)

    def health(self) -> dict:
        ing = self.ingestor.health()
        if not self.s.token:
            ing["state"] = "no_token"
        return {"ingestor": ing, "polls": self.store.query("SELECT * FROM poll_status ORDER BY endpoint"),
                "bus_subscribers": self.bus.subscribers, "ingest_enabled": self.s.ingest and bool(self.s.token),
                "poll_enabled": self.s.poll}

    async def stop(self) -> None:
        self.ingestor.stop()
        self.pollers.stop()
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.client.close()

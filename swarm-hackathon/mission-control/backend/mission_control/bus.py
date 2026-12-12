"""In-process pub/sub that fans updates out to UI WebSocket / SSE clients."""

from __future__ import annotations

import asyncio
import time
from typing import Any


class Bus:
    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self.published = 0

    def subscribe(self, maxsize: int = 2000) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, topic: str, **payload: Any) -> None:
        msg = {"topic": topic, "ts": time.time(), **payload}
        self.published += 1
        for q in list(self._subs):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:  # slow UI client: drop its oldest message, keep newest
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass

    @property
    def subscribers(self) -> int:
        return len(self._subs)

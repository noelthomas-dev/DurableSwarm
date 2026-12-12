"""Live push hub: WebSocket /api/live and SSE /api/live/sse. Messages are {"topic": ..., "data": ...};
the UI refetches the affected panel on each topic (same pattern as mission-control)."""
from __future__ import annotations

import asyncio
import json
import time


class Hub:
    def __init__(self):
        self.clients: set[asyncio.Queue] = set()
        self.sent = 0

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self.clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.clients.discard(q)

    def publish(self, topic: str, data=None) -> None:
        msg = json.dumps({"topic": topic, "data": data, "ts": time.time()}, default=str)
        for q in list(self.clients):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                self.clients.discard(q)   # slow client: drop it, it will reconnect and refetch
        self.sent += 1

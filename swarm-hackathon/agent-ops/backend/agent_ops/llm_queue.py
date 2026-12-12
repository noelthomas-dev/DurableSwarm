"""Global LLM priority queue. EVERY provider call in the service goes through `LLMQueue.call`.

- Concurrency is the number of worker tasks (1 tonight: the local server handles one request at a time;
  4 on match day per spec s3). A worker takes the lowest (priority, seq) item, so coordinator and
  human-triggered calls (priority 0-1) jump ahead of monitors (5).
- Each call has a timeout. On timeout the request is cancelled and the caller gets ProviderError.
- `in_flight` is counted around the provider await; if it ever exceeds `concurrency` the violation is counted
  (and tests assert it stays 0). Start/end times of the last 500 calls are kept so overlap can be checked.
"""
from __future__ import annotations

import asyncio
import itertools
import time
from collections import deque
from dataclasses import dataclass, field

from .providers import LLMRequest, LLMResult, ProviderError


@dataclass(order=True)
class _Item:
    priority: int
    seq: int
    req: LLMRequest = field(compare=False)
    fut: asyncio.Future = field(compare=False)
    run_id: str = field(compare=False, default="")
    enqueued_at: float = field(compare=False, default=0.0)


class LLMQueue:
    def __init__(self, provider, concurrency: int = 1, timeout_s: float = 180.0, on_change=None):
        self.provider = provider
        self.concurrency = max(1, int(concurrency))
        self.timeout_s = timeout_s
        self.on_change = on_change or (lambda: None)
        self._q: asyncio.PriorityQueue[_Item] = asyncio.PriorityQueue()
        self._seq = itertools.count()
        self._workers: list[asyncio.Task] = []
        self._pending: dict[int, _Item] = {}
        self.running: dict[int, dict] = {}
        self.in_flight = 0
        self.max_in_flight = 0
        self.violations = 0
        self.completed = 0
        self.errors = 0
        self.timeouts = 0
        self.intervals: deque[tuple[float, float, str]] = deque(maxlen=500)

    def start(self) -> None:
        if not self._workers:
            self._workers = [asyncio.create_task(self._worker(i), name=f"llm-worker-{i}")
                             for i in range(self.concurrency)]

    async def stop(self) -> None:
        for w in self._workers:
            w.cancel()
        for w in self._workers:
            try:
                await w
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._workers = []

    async def call(self, req: LLMRequest, priority: int = 5, run_id: str = "") -> tuple[LLMResult, dict]:
        """Enqueue and wait. Returns (result, timing) where timing has queue_wait_ms, latency_ms, started/finished."""
        self.start()
        loop = asyncio.get_running_loop()
        item = _Item(priority, next(self._seq), req, loop.create_future(), run_id, time.time())
        self._pending[item.seq] = item
        await self._q.put(item)
        self.on_change()
        return await item.fut

    async def _worker(self, idx: int) -> None:
        while True:
            item = await self._q.get()
            self._pending.pop(item.seq, None)
            if item.fut.cancelled():
                continue
            started = time.time()
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            if self.in_flight > self.concurrency:
                self.violations += 1
            self.running[item.seq] = {"run_id": item.run_id, "agent": item.req.agent, "model": item.req.model,
                                      "priority": item.priority, "started_at": started}
            self.on_change()
            try:
                res = await asyncio.wait_for(self.provider.complete(item.req), timeout=self.timeout_s)
                err = None
            except asyncio.TimeoutError:
                self.timeouts += 1
                res, err = None, ProviderError(f"LLM call timed out after {self.timeout_s:.0f} s")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - surfaced to the caller
                res, err = None, exc if isinstance(exc, ProviderError) else ProviderError(repr(exc))
            finally:
                finished = time.time()
                self.in_flight -= 1
                self.running.pop(item.seq, None)
                self.intervals.append((started, finished, item.req.agent))
            if err:
                self.errors += 1
            else:
                self.completed += 1
            timing = {"queue_wait_ms": (started - item.enqueued_at) * 1000, "latency_ms": (finished - started) * 1000,
                      "started_at": started, "finished_at": finished}
            if not item.fut.done():
                if err:
                    err.timing = timing  # type: ignore[attr-defined]
                    item.fut.set_exception(err)
                else:
                    item.fut.set_result((res, timing))
            self.on_change()

    def overlaps(self) -> int:
        """Number of recorded call pairs whose [start, end] intervals overlap (must be 0 at concurrency 1)."""
        iv = sorted(self.intervals)
        return sum(1 for a, b in zip(iv, iv[1:]) if b[0] < a[1] - 1e-6)

    def snapshot(self) -> dict:
        now = time.time()
        pending = sorted(self._pending.values())
        return {
            "concurrency": self.concurrency, "depth": len(pending), "in_flight": self.in_flight,
            "max_in_flight_observed": self.max_in_flight, "violations": self.violations,
            "overlaps_recent": self.overlaps(), "completed": self.completed, "errors": self.errors,
            "timeouts": self.timeouts, "timeout_s": self.timeout_s,
            "queued": [{"run_id": i.run_id, "agent": i.req.agent, "priority": i.priority,
                        "waiting_s": round(now - i.enqueued_at, 1)} for i in pending],
            "running": [{**r, "running_s": round(now - r["started_at"], 1)} for r in self.running.values()],
        }

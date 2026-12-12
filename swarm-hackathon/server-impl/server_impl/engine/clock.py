"""Wall-clock tick scheduler.

Real game: 1 tick per 1000 ms. The loop schedules boundaries against a
monotonic deadline (next = previous + tick_ms) so ticks do not drift when a
tick takes a few ms to compute. If a tick overruns its slot, the next one
starts immediately and the deadline is re-based (no burst catch-up).

Speed control: TICK_MS / SIM_SPEED env vars at boot, or POST /v1/admin/speed at
runtime. POST /v1/admin/pause|resume|step|reset control the loop for tests and
practice. Bots get an `on_tick` callback after every tick (they submit actions
into the same queue as teams, which execute at the next boundary).
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable

from .tick import run_tick
from .world import World

log = logging.getLogger("server_impl.clock")


class TickLoop:
    def __init__(self, world: World):
        self.world = world
        self.tick_ms: float = world.settings.effective_tick_ms
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()
        self.after_tick: list[Callable[[World], Awaitable[None] | None]] = []
        self.last_tick_wall: float | None = None
        self.tick_walls: list[float] = []   # wall timestamps of the last ticks (for /metrics + verification)

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="tick-loop")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    # -------------------------------------------------------------- control
    def set_speed(self, tick_ms: float | None = None, sim_speed: float | None = None) -> float:
        if tick_ms is not None:
            self.tick_ms = float(tick_ms)
        elif sim_speed is not None:
            self.tick_ms = 1000.0 / float(sim_speed)
        self._wake.set()
        return self.tick_ms

    def pause(self) -> None:
        self.world.paused = True

    def resume(self) -> None:
        self.world.paused = False
        self._wake.set()

    async def step(self, n: int = 1) -> int:
        for _ in range(n):
            await self._do_tick()
        return self.world.tick

    async def _do_tick(self) -> None:
        async with self._lock:
            try:
                await run_tick(self.world)
            except Exception:
                log.exception("tick %s failed", self.world.tick)
            now = time.time()
            self.last_tick_wall = now
            self.tick_walls.append(now)
            if len(self.tick_walls) > 600:
                del self.tick_walls[:-600]
            for cb in list(self.after_tick):
                try:
                    r = cb(self.world)
                    if asyncio.iscoroutine(r):
                        await r
                except Exception:
                    log.exception("after_tick callback failed")

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.tick_ms / 1000.0
        while True:
            if self.world.paused:
                self._wake.clear()
                await self._wake.wait()
                deadline = loop.time() + self.tick_ms / 1000.0
                continue
            delay = deadline - loop.time()
            if delay > 0:
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=delay)
                    # woken early by a speed change / resume: recompute the deadline
                    deadline = loop.time() + self.tick_ms / 1000.0 if self._wake.is_set() else deadline
                    if self._wake.is_set():
                        continue
                except asyncio.TimeoutError:
                    pass
            if self.world.paused:
                continue
            await self._do_tick()
            deadline += self.tick_ms / 1000.0
            if deadline < loop.time():
                deadline = loop.time()

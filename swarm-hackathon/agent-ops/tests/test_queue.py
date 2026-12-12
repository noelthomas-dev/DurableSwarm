"""LLM queue: concurrency 1 is enforced (no overlapping provider calls), priority order, timeouts."""
import asyncio
import time

import pytest

from agent_ops.llm_queue import LLMQueue
from agent_ops.providers import LLMRequest, LLMResult, ProviderError


class SlowProvider:
    """Records the wall-clock interval of every call and how many were in flight at once."""

    def __init__(self, delay=0.03):
        self.delay = delay
        self.active = 0
        self.max_active = 0
        self.order: list[str] = []

    async def complete(self, req):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        self.order.append(req.agent)
        try:
            await asyncio.sleep(self.delay)
        finally:
            self.active -= 1
        return LLMResult(text="{}", input_tokens=1, output_tokens=1)


def req(agent):
    return LLMRequest(agent=agent, model="m", system="s", user="u")


async def test_concurrency_one_never_overlaps():
    p = SlowProvider()
    q = LLMQueue(p, concurrency=1, timeout_s=5)
    results = await asyncio.gather(*(q.call(req(f"a{i}"), priority=i % 3) for i in range(12)))
    assert len(results) == 12
    assert p.max_active == 1, "provider saw concurrent requests"
    assert q.max_in_flight == 1 and q.violations == 0
    assert q.overlaps() == 0
    ivs = sorted(q.intervals)
    assert all(b[0] >= a[1] for a, b in zip(ivs, ivs[1:]))
    await q.stop()


async def test_priority_order_coordinator_first():
    p = SlowProvider(delay=0.05)
    q = LLMQueue(p, concurrency=1, timeout_s=5)
    first = asyncio.create_task(q.call(req("blocker"), priority=5))
    await asyncio.sleep(0.01)                      # blocker is now running; queue the rest
    tasks = [asyncio.create_task(q.call(req(f"monitor{i}"), priority=5)) for i in range(3)]
    tasks.append(asyncio.create_task(q.call(req("coordinator"), priority=0)))
    await asyncio.sleep(0.01)
    snap = q.snapshot()
    assert snap["depth"] == 4 and snap["in_flight"] == 1
    assert snap["queued"][0]["agent"] == "coordinator"
    await asyncio.gather(first, *tasks)
    assert p.order[:2] == ["blocker", "coordinator"]
    assert p.order[2:] == ["monitor0", "monitor1", "monitor2"]      # FIFO within a priority
    await q.stop()


async def test_timeout_surfaces_provider_error_and_frees_the_slot():
    p = SlowProvider(delay=0.5)
    q = LLMQueue(p, concurrency=1, timeout_s=0.05)
    with pytest.raises(ProviderError, match="timed out"):
        await q.call(req("slow"))
    assert q.timeouts == 1 and q.in_flight == 0
    p.delay = 0.0
    res, timing = await q.call(req("next"))
    assert res.text == "{}" and timing["latency_ms"] >= 0
    await q.stop()


async def test_concurrency_four_for_match_day():
    p = SlowProvider(delay=0.05)
    q = LLMQueue(p, concurrency=4, timeout_s=5)
    t0 = time.time()
    await asyncio.gather(*(q.call(req(f"a{i}")) for i in range(8)))
    assert p.max_active == 4 and q.violations == 0
    assert time.time() - t0 < 0.3
    await q.stop()


def test_local_provider_is_forced_to_concurrency_one(monkeypatch):
    from agent_ops.config import load_settings
    monkeypatch.setenv("LLM_CONCURRENCY", "3")
    assert load_settings(provider="local").concurrency == 1
    assert load_settings(provider="anthropic").concurrency == 3

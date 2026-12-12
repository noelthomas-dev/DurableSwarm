"""Budget math: price table, ledger totals == sum of per-call usage, soft/hard limits."""
import pytest

from agent_ops.pricing import cost_usd
from agent_ops.providers.mock import MockProvider


def test_price_table():
    assert cost_usd("claude-opus-5-5", 1_000_000, 0) == pytest.approx(4.0)
    assert cost_usd("claude-opus-5-5", 0, 1_000_000) == pytest.approx(20.0)
    assert cost_usd("claude-opus-5-5", 0, 0, cached_tokens=1_000_000) == pytest.approx(0.20)
    assert cost_usd("claude-sonnet-5-5", 1000, 500, 2000) == pytest.approx((1000 * 2 + 500 * 10 + 2000 * 0.10) / 1e6)
    assert cost_usd("claude-haiku-5-5", 10_000, 1000) == pytest.approx((10_000 * 0.10 + 1000 * 0.50) / 1e6)
    # Haiku long-prompt tier above 100K tokens
    assert cost_usd("claude-haiku-5-5", 150_000, 0) == pytest.approx(150_000 * 0.50 / 1e6)
    assert cost_usd("claude-opus-5-5", 0, 0, cache_write_tokens=1_000_000) == pytest.approx(5.0)
    assert cost_usd("qwen4-35b-a3b", 1000, 1000) == 0.0


async def test_ledger_totals_match_per_call_records(make_engine, fake_mc, monkeypatch):
    from agent_ops import prompts
    monkeypatch.setitem(prompts.ROLE_ACTION_KINDS, "contracts_scout", ["submit_rfp_bid"])   # mock reply proposes a bid
    fake_mc.add_rfp("rfp-9", 1000)
    e = make_engine()
    for agent in ("contracts_scout", "market_analyst", "competitor_intel"):
        await e.run_monitor(agent, "heartbeat", [])
    await e.run_coordinator("heartbeat")
    calls = e.store.q("SELECT * FROM llm_calls")
    led = e.ledger()
    assert led["totals"]["calls"] == len(calls) == 4
    for f in ("input_tokens", "output_tokens", "cached_tokens"):
        assert led["totals"][f] == sum(c[f] for c in calls)
    assert led["totals"]["would_usd"] == pytest.approx(sum(c["would_usd"] for c in calls))
    assert sum(a["would_usd"] for a in led["per_agent"]) == pytest.approx(led["totals"]["would_usd"])
    for c in calls:   # would-cost uses the role's match-day model price, with the system prompt as a cached prefix
        assert (c["would_input_tokens"] + c["would_cached_tokens"] + c["would_cache_write_tokens"]
                == c["input_tokens"] + c["cached_tokens"] + c["cache_write_tokens"])
        exp = cost_usd(c["would_model"], c["would_input_tokens"], c["output_tokens"], c["would_cached_tokens"],
                       c["would_cache_write_tokens"])
        assert c["would_usd"] == pytest.approx(exp) and c["usd"] == 0.0
    # first call of a role writes the cache, a repeat within 5 min reads it
    await e.run_monitor("contracts_scout", "heartbeat", [])
    last = e.store.q("SELECT * FROM llm_calls WHERE agent='contracts_scout' ORDER BY id")
    assert last[0]["would_cache_write_tokens"] > 0 and last[0]["would_cached_tokens"] == 0
    assert last[-1]["would_cached_tokens"] > 0 and last[-1]["would_cache_write_tokens"] == 0
    runs = e.store.q("SELECT * FROM runs")
    assert sum(r["input_tokens"] for r in runs) == e.ledger()["totals"]["input_tokens"]


async def test_soft_limit_stretches_heartbeat_and_falls_back(make_engine):
    e = make_engine()
    lines = e.s.budget["lines"]
    soft = float(e.s.budget.get("soft_frac", 0.8))
    hb = e.heartbeat_for("market_analyst")
    e.store.insert("manual_spend", {"ts": 0, "line": "runtime", "usd": lines["runtime"] * (soft + 1.0) / 2, "note": "",
                                    "actor": "t"})                       # between the soft and the hard limit
    assert e.budget_state("runtime")["soft"] and not e.budget_state("runtime")["hard"]
    assert e.heartbeat_for("market_analyst") == hb * 2
    line = e.s.agents["coordinator"].budget_line
    e.store.insert("manual_spend", {"ts": 0, "line": line, "usd": lines[line] * (soft + 1.0) / 2, "note": "", "actor": "t"})
    await e.run_coordinator("heartbeat")
    run = e.store.one("SELECT * FROM runs WHERE agent='coordinator'")
    assert run["would_model"] == "claude-haiku-5-5"                      # Sonnet coordinator falls back to Haiku


async def test_hard_limit_disables_line(make_engine):
    e = make_engine()
    e.store.insert("manual_spend", {"ts": 0, "line": "runtime", "usd": e.s.budget["lines"]["runtime"] + 1.0, "note": "",
                                    "actor": "t"})
    e.store.exec("UPDATE agent_state SET next_heartbeat_tick=0")
    e._schedule_agents(1000)
    assert "market_analyst" not in e.busy and "crash_diagnostician" not in e.busy
    st = {a["agent"]: a["status"] for a in e.agents_status()}
    assert st["market_analyst"] == "budget_stop"
    assert e.store.one("SELECT * FROM events WHERE kind='budget_hard_limit'")

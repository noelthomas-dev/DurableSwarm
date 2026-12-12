"""Anthropic list prices per 1M tokens (claude-api skill table cached 2026-11-03; spec s8).

(input, output, cache_read, cache_write_5m). Cache writes are 1.25x input; cache reads per the table
(Opus 5.5 $0.20, Sonnet 5.5 $0.10, Haiku 5.5 0.1x = $0.01, Fable 5.2 $0.20).
Haiku 5.5 prompts above 100K tokens are billed at $0.50 / $2.50.
"""
from __future__ import annotations

PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-fable-5-2": (8.00, 40.00, 0.20, 10.00),
}
HAIKU_LONG = (0.50, 2.50, 0.05, 0.625)


def cost_usd(model: str, input_tokens: int, output_tokens: int, cached_tokens: int = 0,
             cache_write_tokens: int = 0) -> float:
    """input_tokens = uncached prompt tokens (Anthropic `usage.input_tokens` semantics)."""
    p = PRICES.get(model)
    if p is None:
        return 0.0
    if model == "claude-haiku-5-5" and (input_tokens + cached_tokens + cache_write_tokens) > 100_000:
        p = HAIKU_LONG
    i, o, cr, cw = p
    return (input_tokens * i + output_tokens * o + cached_tokens * cr + cache_write_tokens * cw) / 1_000_000

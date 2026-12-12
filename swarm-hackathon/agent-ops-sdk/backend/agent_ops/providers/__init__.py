"""LLM providers. Every call goes through llm_queue.LLMQueue, never directly.

  agent_sdk  Claude Agent SDK (`claude-agent-sdk`): one agent session per run, in-process MCP tools only (default)
  anthropic  official `anthropic` SDK (AsyncAnthropic), static system prompt marked cacheable (fallback)
  local      OpenAI-compatible chat completions (qwen on :8080), raw httpx
  mock       deterministic canned responses (tests, UI work without a model)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LLMRequest:
    agent: str
    model: str
    system: str            # static, cacheable part (role prompt + schema)
    user: str              # dynamic part (digest, triggers, open cards)
    max_tokens: int = 2048
    effort: str | None = None      # "auto", a fixed level (low | medium | high | xhigh | max), or None = model default
    history: list[dict] = field(default_factory=list)   # extra turns for the repair call
    # agent_sdk only (other providers ignore these): the run's in-process tools (sdk_tools.RunToolkit), the
    # session's turn cap and its dollar cap (the remaining budget line, capped per run)
    toolkit: Any = None
    max_turns: int | None = None
    max_budget_usd: float | None = None


def thinking_and_effort(effort: str | None) -> tuple[dict | None, str | None]:
    """The `thinking` config and the fixed effort level to send for an `LLMRequest.effort` value.

    "auto" = adaptive thinking: the model decides when and how much to think, with no fixed effort level.
    """
    if effort == "auto":
        return {"type": "adaptive"}, None
    return None, effort


@dataclass
class LLMResult:
    text: str
    input_tokens: int = 0          # uncached prompt tokens
    cached_tokens: int = 0         # prompt tokens read from cache
    cache_write_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    stop_reason: str | None = None
    meta: dict = field(default_factory=dict)
    cost_usd: float | None = None  # provider-reported cost (Agent SDK ResultMessage.total_cost_usd); None = price it


class ProviderError(RuntimeError):
    """`result` (optional) carries the usage of a call that failed after spending tokens, for the ledger."""

    def __init__(self, msg: str, result: LLMResult | None = None):
        super().__init__(msg)
        self.result = result


def make_provider(settings):
    if settings.provider == "agent_sdk":
        from .agent_sdk import AgentSdkProvider
        return AgentSdkProvider(timeout=settings.llm_timeout_s)
    if settings.provider == "local":
        from .local import LocalProvider
        return LocalProvider(settings.local_url, thinking=settings.local_thinking, timeout=settings.llm_timeout_s)
    if settings.provider == "anthropic":
        from .anthropic_provider import AnthropicProvider
        return AnthropicProvider(timeout=settings.llm_timeout_s)
    if settings.provider == "mock":
        from .mock import MockProvider
        return MockProvider()
    raise ValueError(f"unknown provider {settings.provider!r}")

"""LLM providers. Every call goes through llm_queue.LLMQueue, never directly.

  local      OpenAI-compatible chat completions (tonight: qwen4-35b-a3b on :8080), raw httpx
  anthropic  official `anthropic` SDK (AsyncAnthropic), static system prompt marked cacheable
  mock       deterministic canned responses (tests, UI work without a model)
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LLMRequest:
    agent: str
    model: str
    system: str            # static, cacheable part (role prompt + schema)
    user: str              # dynamic part (digest, triggers, open cards)
    max_tokens: int = 2048
    effort: str | None = None
    history: list[dict] = field(default_factory=list)   # extra turns for the repair call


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


class ProviderError(RuntimeError):
    pass


def make_provider(settings):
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

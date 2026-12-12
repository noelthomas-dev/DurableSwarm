"""Anthropic provider (match day): official SDK, AsyncAnthropic.

- Credentials: the zero-arg client reads ANTHROPIC_API_KEY (or an `ant auth login` profile).
- Prompt caching: the static role prompt + card schema is the `system` block marked
  `cache_control: ephemeral`; the per-call digest goes in the user turn after the breakpoint, so repeated calls
  of one role read the system prefix from cache (`usage.cache_read_input_tokens`).
- Reasoning: effort "auto" sends `thinking: {"type": "adaptive"}` and no fixed effort, so the model decides how
  much to think. A fixed level goes in `output_config.effort`; the 5.x models think adaptively by default.
- JSON is requested by instruction and validated by Pydantic (with one repair call) rather than
  `output_config.format`, because proposed actions are open objects (48 action shapes).
- Not testable tonight (no key): covered by tests/test_providers.py with a mocked client.
"""
from __future__ import annotations

from . import LLMRequest, LLMResult, ProviderError, thinking_and_effort


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, *, timeout: float = 180.0, client=None):
        if client is None:
            import anthropic
            client = anthropic.AsyncAnthropic(timeout=timeout, max_retries=2)
        self.client = client

    def build_params(self, req: LLMRequest) -> dict:
        params = {
            "model": req.model,
            "max_tokens": req.max_tokens,
            "system": [{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": req.user}, *req.history],
        }
        thinking, effort = thinking_and_effort(req.effort)
        if thinking:
            params["thinking"] = thinking
        if effort:
            params["output_config"] = {"effort": effort}
        return params

    async def complete(self, req: LLMRequest) -> LLMResult:
        import anthropic
        try:
            resp = await self.client.messages.create(**self.build_params(req))
        except anthropic.RateLimitError as exc:
            raise ProviderError(f"anthropic rate limited after retries: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"anthropic HTTP {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(f"anthropic connection error: {exc}") from exc
        if resp.stop_reason == "refusal":
            cat = getattr(getattr(resp, "stop_details", None), "category", None)
            raise ProviderError(f"model refused (category={cat})")
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        u = resp.usage
        return LLMResult(
            text=text,
            input_tokens=int(u.input_tokens or 0),
            cached_tokens=int(getattr(u, "cache_read_input_tokens", 0) or 0),
            cache_write_tokens=int(getattr(u, "cache_creation_input_tokens", 0) or 0),
            output_tokens=int(u.output_tokens or 0),
            model=resp.model,
            stop_reason=resp.stop_reason,
            meta={"request_id": getattr(resp, "_request_id", None)},
        )

    async def aclose(self):
        close = getattr(self.client, "close", None)
        if close:
            await close()

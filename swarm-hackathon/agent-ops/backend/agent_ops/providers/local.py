"""OpenAI-compatible local server (llama.cpp-style). Tonight: qwen4-35b-a3b at http://localhost:8080/v1.

The server handles ONE request at a time; concurrency is enforced by the global LLMQueue, not here.
We ask for JSON (`response_format: json_object`) and disable thinking by default (`chat_template_kwargs`),
which cut a typical monitor call from ~3 s to ~1 s in a quick test.
"""
from __future__ import annotations

import httpx

from . import LLMRequest, LLMResult, ProviderError


class LocalProvider:
    name = "local"

    def __init__(self, base_url: str, *, thinking: bool = False, timeout: float = 180.0):
        self.base_url = base_url.rstrip("/")
        self.thinking = thinking
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=5.0))

    async def complete(self, req: LLMRequest) -> LLMResult:
        messages = [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}, *req.history]
        body = {
            "model": req.model,
            "messages": messages,
            "max_tokens": req.max_tokens,
            "response_format": {"type": "json_object"},
            "chat_template_kwargs": {"enable_thinking": self.thinking},
        }
        try:
            r = await self.client.post(f"{self.base_url}/chat/completions", json=body)
        except httpx.HTTPError as exc:
            raise ProviderError(f"local LLM unreachable: {exc!r}") from exc
        if r.status_code != 200:
            raise ProviderError(f"local LLM HTTP {r.status_code}: {r.text[:300]}")
        d = r.json()
        choice = (d.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        usage = d.get("usage") or {}
        prompt = int(usage.get("prompt_tokens") or 0)
        cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        return LLMResult(
            text=msg.get("content") or "",
            input_tokens=max(0, prompt - cached),
            cached_tokens=cached,
            output_tokens=int(usage.get("completion_tokens") or 0),
            model=d.get("model", req.model),
            stop_reason=choice.get("finish_reason"),
            meta={"timings": d.get("timings"), "reasoning_chars": len(msg.get("reasoning_content") or "")},
        )

    async def aclose(self):
        await self.client.aclose()

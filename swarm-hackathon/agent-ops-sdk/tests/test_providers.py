"""Provider adapters: Anthropic (mocked SDK client: caching, usage mapping, refusal) and local (HTTP shape)."""
import json
from types import SimpleNamespace

import httpx
import pytest

from agent_ops.providers import LLMRequest, ProviderError
from agent_ops.providers.anthropic_provider import AnthropicProvider
from agent_ops.providers.local import LocalProvider
from agent_ops.providers.mock import MockProvider


class FakeMessages:
    def __init__(self, resp):
        self.resp = resp
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        return self.resp


def fake_resp(text='{"cards": []}', stop="end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=120, output_tokens=40, cache_read_input_tokens=3000,
                              cache_creation_input_tokens=0),
        model="claude-haiku-5-5", stop_reason=stop, stop_details=SimpleNamespace(category="cyber"))


async def test_anthropic_caches_static_system_prompt_and_maps_usage():
    msgs = FakeMessages(fake_resp())
    p = AnthropicProvider(client=SimpleNamespace(messages=msgs))
    req = LLMRequest(agent="market_analyst", model="claude-haiku-5-5", system="STATIC ROLE PROMPT",
                     user="dynamic digest", max_tokens=900, effort="low")
    res = await p.complete(req)
    k = msgs.kwargs
    assert k["model"] == "claude-haiku-5-5" and k["max_tokens"] == 900
    assert k["system"] == [{"type": "text", "text": "STATIC ROLE PROMPT", "cache_control": {"type": "ephemeral"}}]
    assert k["messages"] == [{"role": "user", "content": "dynamic digest"}]
    assert k["output_config"] == {"effort": "low"}
    assert "thinking" not in k and "temperature" not in k
    assert res.text == '{"cards": []}'
    assert (res.input_tokens, res.cached_tokens, res.output_tokens) == (120, 3000, 40)


async def test_anthropic_auto_effort_asks_for_adaptive_thinking_without_a_fixed_effort():
    msgs = FakeMessages(fake_resp())
    p = AnthropicProvider(client=SimpleNamespace(messages=msgs))
    await p.complete(LLMRequest(agent="market_analyst", model="claude-fable-5-2", system="S", user="U",
                                effort="auto"))
    assert msgs.kwargs["thinking"] == {"type": "adaptive"} and "output_config" not in msgs.kwargs


async def test_anthropic_refusal_raises():
    p = AnthropicProvider(client=SimpleNamespace(messages=FakeMessages(fake_resp(stop="refusal"))))
    with pytest.raises(ProviderError, match="refused"):
        await p.complete(LLMRequest(agent="x", model="claude-opus-5-5", system="s", user="u"))


async def test_local_provider_request_shape_and_usage():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"model": "qwen4-35b-a3b", "choices": [
            {"message": {"content": '{"cards": []}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 800}}})
    p = LocalProvider("http://llm.test/v1")
    p.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    res = await p.complete(LLMRequest(agent="a", model="qwen4-35b-a3b", system="S", user="U", max_tokens=77))
    assert seen["url"] == "http://llm.test/v1/chat/completions"
    b = seen["body"]
    assert b["messages"][0] == {"role": "system", "content": "S"} and b["max_tokens"] == 77
    assert b["response_format"] == {"type": "json_object"}
    assert b["chat_template_kwargs"] == {"enable_thinking": False}
    assert (res.input_tokens, res.cached_tokens, res.output_tokens) == (200, 800, 50)


async def test_local_provider_http_error():
    p = LocalProvider("http://llm.test/v1")
    p.client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503, text="busy")))
    with pytest.raises(ProviderError, match="503"):
        await p.complete(LLMRequest(agent="a", model="m", system="s", user="u"))


async def test_mock_is_deterministic():
    m1, m2 = MockProvider(), MockProvider()
    req = LLMRequest(agent="contracts_scout", model="m", system="s", user='CONTEXT (JSON):\n{"tick": 5, "digest": '
                     '{"open_rfps": [{"rfp_id": "r1", "status": "open", "bid_count": 0, "ceiling_usd": 100}]}}')
    a, b = await m1.complete(req), await m2.complete(req)
    assert a.text == b.text and json.loads(a.text)["cards"][0]["dedupe_key"] == "contract:r1:bid"


def test_model_per_role_config():
    from agent_ops.config import load_settings
    s = load_settings(provider="anthropic")
    assert s.model_for("market_analyst") == "claude-fable-5-2"    # every agent on Fable 5.2 with "auto" effort
    assert s.model_for("coordinator") == "claude-fable-5-2"
    assert s.model_for("coordinator", fallback=True) == "claude-sonnet-5-5"   # past the soft budget limit
    assert s.model_for("crash_diagnostician", escalate=True) == "claude-fable-5-2"
    assert s.agents["market_analyst"].effort == "auto" == s.agents["coordinator"].effort
    loc = load_settings(provider="local")
    assert loc.model_for("coordinator") == "qwen4-35b-a3b"
    assert loc.would_model_for("coordinator") == "claude-fable-5-2"

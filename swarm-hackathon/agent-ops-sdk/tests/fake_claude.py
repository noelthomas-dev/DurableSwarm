"""A fake `claude` CLI for the Agent SDK: a Transport that speaks the CLI's stream-json control protocol.

The real SDK runs on top of it (query(), the control protocol, the in-process MCP bridge, the hook callbacks), so
the provider is tested exactly at the SDK boundary: no subprocess, no network, no API key.

A script is the "model": a list of steps, one per turn.
  ("tool", name, args)   call a tool; a short name means our MCP server (mcp__agentops__<name>); `args` may be a
                         callable(fake) -> dict so a step can use earlier tool results (fake.results)
  ("text", "...")        a plain text turn (ends the session, like a model that stops calling tools)
  ("hang",)              never answer (timeout tests)
Like the real CLI it honours options.tools / max_turns / max_budget_usd, runs PreToolUse / PostToolUse hooks through
the SDK, ends with a result message carrying total_cost_usd and the aggregated usage, and exits non-zero after an
error result (the SDK then raises ResultError after yielding the ResultMessage).
"""
from __future__ import annotations

import asyncio
import itertools
import json

from claude_agent_sdk import ProcessError, Transport

MCP_PREFIX = "mcp__agentops__"
TURN_USAGE = {"input_tokens": 10, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 50,
              "output_tokens": 20}


class FakeClaude(Transport):
    def __init__(self, script, options, *, cost_per_turn: float = 0.01, offer_builtins: bool = False):
        self.script = list(script)
        self.options = options
        self.cost_per_turn = cost_per_turn
        self.offer_builtins = offer_builtins     # simulate a CLI that exposes a built-in tool despite --tools ""
        self.prompt: str | None = None
        self.listed_tools: list[str] = []        # what tools/list on our MCP server returned
        self.results: list[dict] = []            # {"tool", "text", "is_error"} per executed tool call
        self.executed_builtins: list[str] = []   # must stay empty
        self.denied: list[str] = []
        self.stopped_by_hook = False
        self.result: dict | None = None
        self._hooks: dict[str, list[str]] = {}
        self._out: asyncio.Queue = asyncio.Queue()
        self._pending: dict[str, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self._task: asyncio.Task | None = None
        self._input_ended = asyncio.Event()
        self._ready = False

    # ------------------------------------------------------------------ Transport interface
    async def connect(self) -> None:
        self._ready = True

    def is_ready(self) -> bool:
        return self._ready

    async def write(self, data: str) -> None:
        for line in data.splitlines():
            if not line.strip():
                continue
            msg = json.loads(line)
            if msg.get("type") == "control_request" and msg["request"].get("subtype") == "initialize":
                for event, matchers in (msg["request"].get("hooks") or {}).items():
                    self._hooks[event] = [cid for m in matchers for cid in m.get("hookCallbackIds", [])]
                self._emit({"type": "control_response", "response": {
                    "subtype": "success", "request_id": msg["request_id"], "response": {"commands": []}}})
            elif msg.get("type") == "control_response":
                fut = self._pending.pop(msg["response"].get("request_id"), None)
                if fut and not fut.done():
                    fut.set_result(msg["response"])
            elif msg.get("type") == "user":
                self.prompt = msg["message"]["content"]
                self._task = asyncio.create_task(self._run())

    async def read_messages(self):
        while True:
            msg = await self._out.get()
            if msg is None:
                if self.result and self.result["is_error"] and self._ready:
                    raise ProcessError("Command failed", exit_code=1)
                return
            yield msg

    async def end_input(self) -> None:
        self._input_ended.set()

    async def close(self) -> None:
        self._ready = False
        if self._task and not self._task.done():
            self._task.cancel()
        self._out.put_nowait(None)

    # ------------------------------------------------------------------ the fake CLI
    def _emit(self, msg: dict) -> None:
        self._out.put_nowait(msg)

    async def _ask(self, request: dict) -> dict:
        rid = f"fake_{next(self._ids)}"
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        self._emit({"type": "control_request", "request_id": rid, "request": request})
        resp = await fut
        if resp.get("subtype") == "error":
            raise RuntimeError(resp.get("error"))
        return resp.get("response") or {}

    async def _mcp(self, message: dict) -> dict:
        return (await self._ask({"subtype": "mcp_message", "server_name": "agentops",
                                 "message": {"jsonrpc": "2.0", **message}}))["mcp_response"]

    async def _hook(self, event: str, tool: str, tool_input: dict, tool_use_id: str, **extra) -> list[dict]:
        return [await self._ask({"subtype": "hook_callback", "callback_id": cid, "tool_use_id": tool_use_id,
                                 "input": {"hook_event_name": event, "session_id": "fake-session", "tool_name": tool,
                                           "tool_input": tool_input, "tool_use_id": tool_use_id, **extra}})
                for cid in self._hooks.get(event, [])]

    def _assistant(self, block: dict, n: int) -> None:
        self._emit({"type": "assistant", "session_id": "fake-session", "message": {
            "id": f"msg_{n}", "model": self.options.model, "role": "assistant", "content": [block],
            "usage": dict(TURN_USAGE)}})

    def _tool_result(self, tool_use_id: str, text: str, is_error: bool) -> None:
        self._emit({"type": "user", "session_id": "fake-session", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tool_use_id, "content": text, "is_error": is_error}]}})

    async def _run(self) -> None:
        o = self.options
        await self._mcp({"id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake-claude", "version": "0"}}})
        await self._mcp({"method": "notifications/initialized"})
        listed = await self._mcp({"id": 2, "method": "tools/list"})
        self.listed_tools = [t["name"] for t in listed["result"]["tools"]]
        builtins = ["Bash", "Read", "Write", "Edit", "WebFetch"] if o.tools is None or self.offer_builtins else []
        self._emit({"type": "system", "subtype": "init", "session_id": "fake-session", "model": o.model,
                    "cwd": str(o.cwd), "permissionMode": o.permission_mode,
                    "tools": builtins + [MCP_PREFIX + t for t in self.listed_tools],
                    "mcp_servers": [{"name": "agentops", "status": "connected"}]})
        turns, subtype, text = 0, "success", ""
        for step in self.script:
            if o.max_turns is not None and turns >= o.max_turns:
                subtype = "error_max_turns"
                break
            if o.max_budget_usd is not None and turns * self.cost_per_turn >= o.max_budget_usd:
                subtype = "error_max_budget_usd"
                break
            turns += 1
            if step[0] == "hang":
                self._assistant({"type": "text", "text": "thinking..."}, turns)
                await asyncio.Event().wait()
            if step[0] == "api_error":
                subtype, text = "api_error", "API Error: 529 Overloaded"
                break
            if step[0] == "text":
                text = step[1]
                self._assistant({"type": "text", "text": text}, turns)
                break
            name = step[1]
            args = step[2](self) if callable(step[2]) else step[2]
            full = name if name[:1].isupper() or name.startswith("mcp__") else MCP_PREFIX + name
            tid = f"toolu_{turns}"
            self._assistant({"type": "tool_use", "id": tid, "name": full, "input": args}, turns)
            known = full in builtins or (full.startswith(MCP_PREFIX) and full[len(MCP_PREFIX):] in self.listed_tools)
            if not known:
                self._tool_result(tid, f"Error: No such tool available: {full}", True)
                self.results.append({"tool": full, "text": "no such tool", "is_error": True})
                continue
            pre = await self._hook("PreToolUse", full, args, tid)
            if any((h.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny" for h in pre):
                self.denied.append(full)
                self._tool_result(tid, "denied by hook", True)
                self.results.append({"tool": full, "text": "denied by hook", "is_error": True})
                continue
            if not full.startswith(MCP_PREFIX):
                self.executed_builtins.append(full)
                self._tool_result(tid, "(built-in tool ran)", False)
                continue
            resp = await self._mcp({"id": 100 + turns, "method": "tools/call",
                                    "params": {"name": full[len(MCP_PREFIX):], "arguments": args}})
            res = resp.get("result") or {"content": [{"type": "text", "text": json.dumps(resp.get("error"))}],
                                         "isError": True}
            out = "".join(c.get("text", "") for c in res.get("content", []))
            self.results.append({"tool": full, "text": out, "is_error": bool(res.get("isError"))})
            self._tool_result(tid, out, bool(res.get("isError")))
            post = await self._hook("PostToolUse", full, args, tid, tool_response=res)
            if any(h.get("continue") is False for h in post):
                self.stopped_by_hook = True
                break
        usage = {k: v * turns for k, v in TURN_USAGE.items()}
        is_error = subtype != "success"
        if subtype == "api_error":      # the CLI reports an API failure as subtype "success" with is_error
            subtype = "success"
        self.result = {"type": "result", "subtype": subtype, "is_error": is_error, "duration_ms": 5,
                       "duration_api_ms": 4, "num_turns": turns, "session_id": "fake-session", "result": text,
                       "total_cost_usd": round(turns * self.cost_per_turn, 6), "usage": usage,
                       "modelUsage": {o.model: {"costUSD": round(turns * self.cost_per_turn, 6)}}}
        self._emit(self.result)
        await self._input_ended.wait()      # like the CLI: exit once stdin is closed
        self._out.put_nowait(None)


class FakeSdk:
    """transport_factory for AgentSdkProvider: one FakeClaude per session, scripts taken per agent in order."""

    def __init__(self, scripts: dict[str, list[list]], **kwargs):
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.kwargs = kwargs
        self.sessions: list[FakeClaude] = []

    def transport(self, req, options) -> FakeClaude:
        script = self.scripts[req.agent].pop(0)
        fake = FakeClaude(script, options, **self.kwargs)
        fake.req = req
        self.sessions.append(fake)
        return fake

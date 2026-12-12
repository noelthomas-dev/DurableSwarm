"""Claude Agent SDK provider (default on match day): every agent run is one Agent SDK session.

- `claude-agent-sdk` drives the CLI bundled in its wheel (claude_agent_sdk/_bundled/claude; no Node needed).
- The session gets ONLY the run's in-process MCP tools (sdk_tools.RunToolkit, server "agentops"): `tools=[]`
  removes every built-in Claude Code tool (Bash, Read, Write, Edit, WebFetch, ...), `allowed_tools` pre-approves
  our tools, `permission_mode="dontAsk"` denies anything else, a PreToolUse hook denies any non-agentops tool as a
  second fence, and `strict_mcp_config` ignores every other MCP config.
- Isolation: `setting_sources=[]` (no user/project/local settings, no CLAUDE.md), an empty private `cwd`, a private
  CLAUDE_CONFIG_DIR/HOME, no session persistence, nonessential traffic (telemetry, error reporting, auto-update)
  off, our service tokens blanked in the CLI's environment, and `verbatim_prompts` so text inside the prompt
  (rival comms) can never trigger @file expansion. The only network peer of the CLI is the Anthropic API.
- Output: the agent ends by calling submit_cards / submit_plan; the validated payload is the result text. A
  PostToolUse hook stops the session right after an accepted submission.
- Cost: ResultMessage.total_cost_usd and its aggregated usage are what the ledger records. `max_turns` and
  `max_budget_usd` (the remaining budget line, capped per run) bound every session.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import tempfile
from pathlib import Path

from ..pricing import cost_usd
from ..sdk_tools import SERVER
from . import LLMRequest, LLMResult, ProviderError, thinking_and_effort

log = logging.getLogger("agent_ops.agent_sdk")

SDK_REPAIR_SUFFIX = "\nDeliver the corrected object by calling {tool} (do not write it as text)."
# defence in depth: tools=[] already removes these; listing them also keeps them out if a CLI default changes
BUILTIN_TOOLS = ["Agent", "Task", "Bash", "BashOutput", "KillShell", "Read", "Write", "Edit", "MultiEdit", "Glob",
                 "Grep", "LS", "NotebookEdit", "NotebookRead", "WebFetch", "WebSearch", "TodoWrite", "Skill",
                 "SlashCommand", "ExitPlanMode", "ListMcpResourcesTool", "ReadMcpResourceTool"]
_SECRETS = ("SPACERACE_API_TOKEN", "CONTROLLER_TOKEN", "CONTROLLER_HTTP_TOKEN", "TEAM_CONTROLLER_TOKEN",
            "SPACERACE_PASSCODE")


class AgentSdkProvider:
    name = "agent_sdk"

    def __init__(self, *, timeout: float = 300.0, transport_factory=None, workdir: str | Path | None = None):
        # Finish (and report the partial spend) before the LLM queue's own timeout cancels the call.
        self.timeout = max(10.0, timeout - 10.0)
        # tests: transport_factory(req, options) -> a fake CLI speaking the stream-json control protocol
        self.transport_factory = transport_factory
        base = Path(workdir or os.environ.get("AGENT_SDK_WORKDIR") or Path(tempfile.gettempdir()) / "agent-ops-sdk")
        self.cwd = base / "cwd"                        # empty: nothing for the agent to discover
        self.home = base / "home"
        for d in (self.cwd, self.home / ".claude"):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ options
    def build_options(self, req: LLMRequest):
        from claude_agent_sdk import ClaudeAgentOptions, HookMatcher

        tk = req.toolkit
        prefix = f"mcp__{SERVER}__"
        submit = prefix + tk.submit_name

        async def pre_tool(inp, _tool_use_id, _ctx):
            name = str((inp or {}).get("tool_name") or "")
            if name.startswith(prefix):
                return {}
            tk.trace.append({"session": tk.session, "tool": name, "ok": False, "ms": 0.0,
                             "input": json.dumps((inp or {}).get("tool_input"), default=str)[:300],
                             "result": "denied by agent-ops: only agentops tools are allowed"})
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": "only agentops tools are allowed"}}

        async def post_tool(inp, _tool_use_id, _ctx):
            if (inp or {}).get("tool_name") == submit and tk.accepted is not None:
                return {"continue_": False, "stopReason": "output submitted"}
            return {}

        env = {
            "HOME": str(self.home),
            "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_TELEMETRY": "1",
            "DISABLE_ERROR_REPORTING": "1",
            "DISABLE_AUTOUPDATER": "1",
            "DISABLE_BUG_COMMAND": "1",
            "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(max(4096, 2 * int(req.max_tokens or 2048))),
            **{k: "" for k in _SECRETS},
        }
        thinking, effort = thinking_and_effort(req.effort)
        return ClaudeAgentOptions(
            system_prompt=req.system,
            model=req.model,
            thinking=thinking,
            effort=effort,
            tools=[],
            allowed_tools=tk.tool_names(),
            disallowed_tools=list(BUILTIN_TOOLS),
            mcp_servers={SERVER: tk.server()},
            strict_mcp_config=True,
            permission_mode="dontAsk",
            setting_sources=[],
            cwd=str(self.cwd),
            max_turns=req.max_turns,
            max_budget_usd=req.max_budget_usd,
            env=env,
            extra_args={"no-session-persistence": None},
            verbatim_prompts=True,
            hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[pre_tool])],
                   "PostToolUse": [HookMatcher(matcher=None, hooks=[post_tool])]},
            stderr=lambda line: log.debug("claude[%s]: %s", req.agent, line[:300]),
        )

    @staticmethod
    def build_prompt(req: LLMRequest) -> str:
        if not req.history:
            return req.user
        # repair session: the previous attempt and the error, then the instruction to resubmit through the tool
        prev = "\n\n".join(f"[{m.get('role')}]\n{m.get('content')}" for m in req.history)
        return (req.user + "\n\nPREVIOUS ATTEMPT AND FEEDBACK:\n" + prev +
                SDK_REPAIR_SUFFIX.format(tool=req.toolkit.submit_name))

    # ------------------------------------------------------------------ session
    async def complete(self, req: LLMRequest) -> LLMResult:
        from claude_agent_sdk import (AssistantMessage, ClaudeSDKError, ResultMessage, SystemMessage, TextBlock,
                                      query)

        tk = req.toolkit
        if tk is None:
            raise ProviderError("agent_sdk provider needs a RunToolkit on the request")
        tk.begin_session()
        options = self.build_options(req)
        transport = self.transport_factory(req, options) if self.transport_factory else None
        usage_by_msg: dict[str, dict] = {}
        texts: list[str] = []
        result = None
        session_id = None
        model = req.model
        try:
            async with asyncio.timeout(self.timeout):
                stream = query(prompt=self.build_prompt(req), options=options, transport=transport)
                async with contextlib.aclosing(stream):
                    async for m in stream:
                        if isinstance(m, AssistantMessage):
                            model = m.model or model
                            if m.usage:
                                usage_by_msg[m.message_id or str(len(usage_by_msg))] = m.usage
                            for b in m.content:
                                if isinstance(b, TextBlock) and b.text.strip():
                                    texts.append(b.text)
                        elif isinstance(m, SystemMessage) and m.subtype == "init":
                            session_id = m.data.get("session_id")
                        elif isinstance(m, ResultMessage):
                            result = m
        except TimeoutError as exc:
            failure = (f"agent session timed out after {self.timeout:.0f} s", exc)
        except ClaudeSDKError as exc:
            # After an error result (max turns, budget cap, API failure) the CLI exits non-zero on purpose and the
            # SDK raises ResultError: the ResultMessage we already hold says why and what it cost.
            failure = None if result is not None else (f"agent SDK error: {exc}"[:500], exc)
        else:
            failure = None if result is not None else ("agent session ended without a result message", None)
        res = self._result(req, tk, result, usage_by_msg, texts, model, session_id)
        if tk.accepted is not None:
            return res          # a validated submission stands, however the session ended afterwards
        if failure:
            raise ProviderError(failure[0], res) from failure[1]
        if result.is_error:
            if result.subtype == "error_max_turns":
                return res      # no submission within max_turns: the engine's single repair session follows
            why = (f"per-run budget cap ${req.max_budget_usd:.4f} reached" if result.subtype == "error_max_budget_usd"
                   else "; ".join(result.errors or []) or (result.result or "").strip() or result.subtype)
            raise ProviderError(f"agent session failed ({why[:300]}) without submitting", res)
        return res

    def _result(self, req: LLMRequest, tk, result, usage_by_msg: dict, texts: list[str], model: str,
                session_id: str | None) -> LLMResult:
        if result is not None and result.usage:
            u = result.usage
        else:   # no ResultMessage (timeout / crash): sum what the assistant messages reported
            u = {}
            for mu in usage_by_msg.values():
                for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"):
                    u[k] = u.get(k, 0) + int(mu.get(k) or 0)
        it, ct = int(u.get("input_tokens") or 0), int(u.get("cache_read_input_tokens") or 0)
        cw, ot = int(u.get("cache_creation_input_tokens") or 0), int(u.get("output_tokens") or 0)
        cost = result.total_cost_usd if result is not None and result.total_cost_usd is not None else None
        if cost is None:
            cost = cost_usd(model, it, ot, ct, cw)
        if tk.accepted_payload is not None:
            text = json.dumps(tk.accepted_payload)
        elif tk.last_payload is not None:
            text = json.dumps(tk.last_payload)
        else:
            text = texts[-1] if texts else ""
        return LLMResult(
            text=text, input_tokens=it, cached_tokens=ct, cache_write_tokens=cw, output_tokens=ot, model=model,
            stop_reason=(result.subtype if result is not None else "incomplete"), cost_usd=cost,
            meta={"session_id": (result.session_id if result is not None else session_id),
                  "num_turns": result.num_turns if result is not None else None,
                  "terminal_reason": getattr(result, "terminal_reason", None) if result is not None else None,
                  "submitted": tk.accepted is not None, "rejections": tk.rejections,
                  "semantic_rejections": tk.semantic_rejections,
                  "model_usage": (result.model_usage if result is not None else None),
                  "tool_calls": [t for t in tk.trace if t["session"] == tk.session]})

    async def aclose(self):
        return None

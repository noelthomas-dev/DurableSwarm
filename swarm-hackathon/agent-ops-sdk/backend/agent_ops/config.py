"""Settings (env) + agent roster (config/agents.toml).

Env (12-factor; docker-compose sets these):
  AGENT_OPS_PROVIDER      agent_sdk | anthropic | local | mock (default agent_sdk)
  AGENT_OPS_SHADOW        1 = shadow mode: agents run, cards/plans are made, handoff to the controller is disabled
                          (logged instead), controller never contacted, own trigger cursor (default 0)
  AGENT_OPS_SHADOW_MAX_USD  shadow mode: total LLM $ after which no more agent runs start; 0 = no cap (default 3)
  AGENT_SDK_WORKDIR       agent_sdk: private cwd/HOME/config dir of the CLI sessions (default $TMPDIR/agent-ops-sdk)
  AGENT_OPS_PORT          API port                            (default 8300)
  AGENT_OPS_DB            SQLite path                         (default data/agent_ops.db)
  AGENT_OPS_CONFIG        roster TOML                         (default config/agents.toml)
  AGENT_OPS_RUNTIME       1 = run agents/scheduler, 0 = API only (default 1)
  AGENT_OPS_STATIC_DIR    built UI to serve on / (default frontend/dist)
  LOCAL_LLM_URL           OpenAI-compatible base              (default http://localhost:8080/v1)
  LOCAL_LLM_MODEL         model id                            (default qwen4-35b-a3b)
  LOCAL_LLM_THINKING      1 = let the local model think        (default 0, faster)
  LLM_CONCURRENCY         global LLM queue concurrency        (default 1 for local/mock, 4 for anthropic/agent_sdk)
  LLM_TIMEOUT_S           per-call timeout                     (default 180; 300 for agent_sdk: one call = a session)
  ANTHROPIC_API_KEY       match day (the SDK also reads `ant auth login` profiles)
  MC_URL                  mission-control API                  (default http://localhost:8200)
  MC_UI_URL               mission-control UI link for the dashboard (default http://localhost:8201)
  CONTROLLER_URL          team-sample controller               (default http://localhost:8410)
  CONTROLLER_TOKEN        optional bearer for POST /v1/plans
  SPACERACE_API_URL       match server, only for GET /v1/schema (default http://localhost:8100)
  BUDGET_BASIS            actual | would : which $ the soft/hard limits use (default: actual for anthropic/agent_sdk,
                          would otherwise)
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # agent-ops/
CLAUDE_PROVIDERS = ("anthropic", "agent_sdk")   # providers that call Claude models (real $)


def _env(name: str, default: str) -> str:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


@dataclass
class AgentCfg:
    name: str
    title: str
    role: str                       # monitor | coordinator
    model_anthropic: str
    heartbeat_ticks: int
    triggers: list[str]
    watches: str = ""
    enabled: bool = True
    debounce_ticks: int = 20
    max_tokens: int = 2048
    priority: int = 5
    budget_line: str = "runtime"
    low_value_triggers: list[str] = field(default_factory=list)
    model_fallback: str | None = None
    model_escalate: str | None = None
    max_turns: int = 6              # agent_sdk: turns per session (each tool round trip is a turn)
    max_run_usd: float = 0.10       # agent_sdk: $ cap of one session (also capped by what is left on the budget line)
    effort: str = "auto"            # "auto" = adaptive thinking, or a fixed level: low | medium | high | xhigh | max


@dataclass
class Settings:
    provider: str
    port: int
    db_path: str
    runtime: bool
    static_dir: str
    local_url: str
    local_model: str
    local_thinking: bool
    concurrency: int
    llm_timeout_s: float
    mc_url: str
    mc_ui_url: str
    controller_url: str
    controller_token: str
    server_url: str
    budget_basis: str
    agents: dict[str, AgentCfg]
    budget: dict
    policy: dict
    shadow: bool = False
    shadow_max_usd: float = 3.0

    def model_for(self, agent: str, *, fallback: bool = False, escalate: bool = False) -> str:
        """Model actually sent to the provider."""
        a = self.agents[agent]
        if self.provider in CLAUDE_PROVIDERS:
            if escalate and a.model_escalate:
                return a.model_escalate
            if fallback and a.model_fallback:
                return a.model_fallback
            return a.model_anthropic
        if self.provider == "local":
            return self.local_model
        return f"mock-{agent}"

    def would_model_for(self, agent: str, *, fallback: bool = False, escalate: bool = False) -> str:
        """Anthropic model whose price table is used for the 'would-cost' (match-day calibration)."""
        a = self.agents[agent]
        if escalate and a.model_escalate:
            return a.model_escalate
        if fallback and a.model_fallback:
            return a.model_fallback
        return a.model_anthropic


def load_roster(path: str | Path) -> tuple[dict[str, AgentCfg], dict, dict]:
    raw = tomllib.loads(Path(path).read_text())
    d = raw.get("defaults", {})
    agents: dict[str, AgentCfg] = {}
    for name, a in raw.get("agents", {}).items():
        m = a.get("model", {})
        agents[name] = AgentCfg(
            name=name, title=a.get("title", name), role=a.get("role", "monitor"),
            model_anthropic=m.get("anthropic", "claude-haiku-5-5"),
            model_fallback=m.get("anthropic_fallback"), model_escalate=m.get("anthropic_escalate"),
            heartbeat_ticks=int(a.get("heartbeat_ticks", 0)), triggers=list(a.get("triggers", [])),
            watches=a.get("watches", ""), enabled=bool(a.get("enabled", True)),
            debounce_ticks=int(a.get("debounce_ticks", d.get("debounce_ticks", 20))),
            max_tokens=int(a.get("max_tokens", d.get("max_tokens", 2048))),
            priority=int(a.get("priority", d.get("priority", 5))),
            budget_line=a.get("budget_line", d.get("budget_line", "runtime")),
            low_value_triggers=list(a.get("low_value_triggers", [])),
            max_turns=int(a.get("max_turns", d.get("max_turns", 6))),
            max_run_usd=float(a.get("max_run_usd", d.get("max_run_usd", 0.10))),
            effort=str(a.get("effort", d.get("effort", "auto"))),
        )
    return agents, raw.get("budget", {}), raw.get("policy", {})


def load_settings(**overrides) -> Settings:
    provider = overrides.pop("provider", None) or _env("AGENT_OPS_PROVIDER", "agent_sdk")
    cfg_path = overrides.pop("config_path", None) or _env("AGENT_OPS_CONFIG", str(ROOT / "config" / "agents.toml"))
    agents, budget, policy = load_roster(cfg_path)
    conc_default = "4" if provider in CLAUDE_PROVIDERS else "1"
    s = Settings(
        provider=provider,
        port=int(_env("AGENT_OPS_PORT", "8300")),
        db_path=_env("AGENT_OPS_DB", str(ROOT / "data" / "agent_ops.db")),
        runtime=_env("AGENT_OPS_RUNTIME", "1") == "1",
        static_dir=_env("AGENT_OPS_STATIC_DIR", str(ROOT / "frontend" / "dist")),
        local_url=_env("LOCAL_LLM_URL", "http://localhost:8080/v1").rstrip("/"),
        local_model=_env("LOCAL_LLM_MODEL", "qwen4-35b-a3b"),
        local_thinking=_env("LOCAL_LLM_THINKING", "0") == "1",
        concurrency=int(_env("LLM_CONCURRENCY", conc_default)),
        llm_timeout_s=float(_env("LLM_TIMEOUT_S", "300" if provider == "agent_sdk" else "180")),
        mc_url=_env("MC_URL", "http://localhost:8200").rstrip("/"),
        mc_ui_url=_env("MC_UI_URL", "http://localhost:8201"),
        controller_url=_env("CONTROLLER_URL", "http://localhost:8410").rstrip("/"),
        controller_token=_env("CONTROLLER_TOKEN", ""),
        server_url=_env("SPACERACE_API_URL", "http://localhost:8100").rstrip("/"),
        budget_basis=_env("BUDGET_BASIS", "actual" if provider in CLAUDE_PROVIDERS else "would"),
        agents=agents, budget=budget, policy=policy,
        shadow=_env("AGENT_OPS_SHADOW", "0") == "1",
        shadow_max_usd=float(_env("AGENT_OPS_SHADOW_MAX_USD", "3")),
    )
    if provider == "local" and s.concurrency != 1:
        # The local server handles ONE request at a time (PLAN.md). Never allow more.
        s.concurrency = 1
    for k, v in overrides.items():
        setattr(s, k, v)
    return s

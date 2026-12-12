"""Runtime configuration. Everything comes from the environment; nothing is hard-coded to one server.

| Env | Default | Meaning |
|---|---|---|
| SPACERACE_API_URL | http://localhost:8100 | Match server base URL (http/https; ws/wss is derived) |
| SPACERACE_API_TOKEN | (empty) | Team bearer token sr-... ; if empty, MC_TOKEN_FILE is read |
| MC_TOKEN_FILE | data/token | File holding the token (written by `mission-control register`) |
| SPACERACE_PASSCODE | (empty) | Event passcode, only used by `mission-control register` |
| MC_DB_PATH | data/mission_control.db | SQLite (WAL) database |
| MC_HOST / MC_PORT | 0.0.0.0 / 8200 | Query API bind |
| MC_INGEST | 1 | Run the stream ingestor + pollers inside the API process (0 = read-only API) |
| MC_POLL | 1 | Run the free-endpoint pollers |
| MC_ALLOW_PAID_DSN | 0 | Allow cold-recovery pulls beyond the free DSN quota (costs real game $) |
| MC_STATIC_DIR | frontend/dist | Built React UI served at / (if present) |
| MC_POLL_SCALE | 1.0 | Multiply every poll cadence (in ticks) by this |
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class PollSpec:
    """One free endpoint. cadence is in game ticks; min_interval_s guards against hammering when the
    server runs sped-up; idle_interval_s refreshes when ticks do not advance (paused / stream down)."""

    name: str
    path: str
    cadence_ticks: int
    auth: bool = True
    min_interval_s: float = 0.8
    idle_interval_s: float = 30.0
    params: dict = field(default_factory=dict)


# Cadences follow reports/agent-orchestration-spec.md s2 (every 5 / 10 / 15 ticks), tightened where a free
# endpoint feeds a live chart. 7 GETs per 5 ticks ~= 1.5 req/s at real time, far under the rate limit.
DEFAULT_POLLS: list[PollSpec] = [
    PollSpec("health", "/v1/health", 5, auth=False, idle_interval_s=5.0),
    PollSpec("whoami", "/v1/company/whoami", 5),
    PollSpec("leaderboard", "/v1/leaderboard", 120),   # real server bills ~$208/call (36 KB at $6000/MB): every 120 ticks only
    PollSpec("macro", "/v1/market/macro", 5, auth=False),
    PollSpec("orderbook", "/v1/market/orderbook", 5, auth=False),
    PollSpec("rfps", "/v1/rfps", 5),
    PollSpec("comms", "/v1/comms", 5, auth=False),
    PollSpec("listings", "/v1/p2p/listings", 15),
    PollSpec("contracts", "/v1/p2p/contracts", 15),
    PollSpec("event", "/v1/event", 120, auth=False, idle_interval_s=300.0),
]


@dataclass
class Settings:
    api_url: str
    token: str
    token_file: Path
    passcode: str
    db_path: Path
    host: str
    port: int
    ingest: bool
    poll: bool
    allow_paid_dsn: bool
    static_dir: Path
    poll_scale: float
    polls: list[PollSpec]

    @property
    def ws_url(self) -> str:
        u = self.api_url.rstrip("/")
        if u.startswith("https://"):
            return "wss://" + u[len("https://"):]
        if u.startswith("http://"):
            return "ws://" + u[len("http://"):]
        return u

    def headers(self) -> dict[str, str]:
        h = {"Accept-Encoding": "gzip", "X-Spacerace-Source": "daemon"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h


def load_settings(**overrides) -> Settings:
    token_file = Path(_env("MC_TOKEN_FILE", str(ROOT / "data" / "token")))
    token = _env("SPACERACE_API_TOKEN")
    if not token and token_file.exists():
        token = token_file.read_text().strip()
    scale = float(_env("MC_POLL_SCALE", "1.0") or 1.0)
    polls = [PollSpec(p.name, p.path, max(1, round(p.cadence_ticks * scale)), p.auth, p.min_interval_s,
                      p.idle_interval_s, dict(p.params)) for p in DEFAULT_POLLS]
    s = Settings(
        api_url=_env("SPACERACE_API_URL", "http://localhost:8100").rstrip("/"),
        token=token,
        token_file=token_file,
        passcode=_env("SPACERACE_PASSCODE"),
        db_path=Path(_env("MC_DB_PATH", str(ROOT / "data" / "mission_control.db"))),
        host=_env("MC_HOST", "0.0.0.0"),
        port=int(_env("MC_PORT", "8200")),
        ingest=_env("MC_INGEST", "1") != "0",
        poll=_env("MC_POLL", "1") != "0",
        allow_paid_dsn=_env("MC_ALLOW_PAID_DSN", "0") == "1",
        static_dir=Path(_env("MC_STATIC_DIR", str(ROOT / "frontend" / "dist"))),
        poll_scale=scale,
        polls=polls,
    )
    for k, v in overrides.items():
        setattr(s, k, v)
    return s

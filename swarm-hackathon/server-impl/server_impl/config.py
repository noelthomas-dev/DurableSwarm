"""Runtime configuration from environment variables.

| Env var | Default | Meaning |
|---|---|---|
| TICK_MS | 1000 | Wall-clock milliseconds per tick (real game: 1000 ms = 8.64 sim hours). |
| SIM_SPEED | 1.0 | Speed multiplier; effective tick_ms = TICK_MS / SIM_SPEED. |
| START_PAUSED | 0 | Start with the clock paused (tests use this plus /v1/admin/step). |
| ADMIN_TOKEN | admin-dev-token | SPACERACE_ADMIN_TOKEN equivalent for /v1/admin/*. |
| STAGE_PASS | sr-watch-dev | Stage Pass token prefix accepted on the broadcast plane. |
| EVENT_PASSCODE | spacerace | Passcode for POST /v1/register ("" = open registration). |
| SITE_PASSWORD | "" | Enables the site password gate when non-empty. |
| BOTS | 1 | Spawn scripted rival companies. |
| WORLD_SEED | 20261212 | Seed for weather, RFP generation and dispersion defaults. |
| WORLD_ID | mv-2026-12-12-practice | Reported by /v1/health. |
| MATCH_TICKS | 10080 | default_match_ticks (docs: 10,080 ticks ~ 10 sim years). |
| DATA_DIR | ./data-runtime | Holds the persisted stream_epoch counter. |
| RATE_LIMIT_RPS / RATE_LIMIT_BURST | 20 / 60 | Per-company token bucket (INVENTED values). |
| DEV_TOKENS | "" | Comma list `name:token` of companies to pre-register at boot (practice convenience). |
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    tick_ms: int = 1000
    sim_speed: float = 1.0
    start_paused: bool = False
    admin_token: str = "admin-dev-token"
    stage_pass: str = "sr-watch-dev"
    event_passcode: str = "spacerace"
    site_password: str = ""
    bots: bool = True
    world_seed: int = 20261212
    world_id: str = "mv-2026-12-12-practice"
    match_ticks: int = 10_080
    data_dir: str = "./data-runtime"
    rate_limit_rps: float = 20.0
    rate_limit_burst: float = 60.0
    dev_tokens: list[tuple[str, str]] = field(default_factory=list)

    @property
    def effective_tick_ms(self) -> float:
        return max(1.0, self.tick_ms / max(self.sim_speed, 1e-6))


def load_settings() -> Settings:
    dev = []
    for item in os.environ.get("DEV_TOKENS", "").split(","):
        item = item.strip()
        if ":" in item:
            name, tok = item.split(":", 1)
            dev.append((name.strip(), tok.strip()))
    return Settings(
        tick_ms=int(os.environ.get("TICK_MS", "1000")),
        sim_speed=float(os.environ.get("SIM_SPEED", "1.0")),
        start_paused=_env_bool("START_PAUSED", False),
        admin_token=os.environ.get("ADMIN_TOKEN", os.environ.get("SPACERACE_ADMIN_TOKEN", "admin-dev-token")),
        stage_pass=os.environ.get("STAGE_PASS", "sr-watch-dev"),
        event_passcode=os.environ.get("EVENT_PASSCODE", "spacerace"),
        site_password=os.environ.get("SITE_PASSWORD", ""),
        bots=_env_bool("BOTS", True),
        world_seed=int(os.environ.get("WORLD_SEED", "20261212")),
        world_id=os.environ.get("WORLD_ID", "mv-2026-12-12-practice"),
        match_ticks=int(os.environ.get("MATCH_TICKS", "10080")),
        data_dir=os.environ.get("DATA_DIR", "./data-runtime"),
        rate_limit_rps=float(os.environ.get("RATE_LIMIT_RPS", "20")),
        rate_limit_burst=float(os.environ.get("RATE_LIMIT_BURST", "60")),
        dev_tokens=dev,
    )

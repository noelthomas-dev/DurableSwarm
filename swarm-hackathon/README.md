# Space Race team stack

Everything a 4-person team needs for the Space Race hackathon (Sat 2026-12-12): a mock match server to practise on,
a ground segment with a live dashboard, an agent layer that surfaces opportunities for humans to approve, and a
deterministic control loop that executes approved plans. Read [`reports/index.html`](reports/index.html) first.

## How the services connect

```
                 ┌──────────────────────────── one team token (.env) ────────────────────────────┐
                 │                                                                                │
 match server ──WS stream + free GETs──► mission-control ──/api/sql, triggers──► agent-ops          │
 (:8100 mock,                            ingestor → SQLite                       monitors → cards   │
  or real URL)                           API :8200  UI :8201                     coordinator → plans│
      ▲   │                                    ▲      ▲                          API :8300  UI :8301│
      │   └──── action_receipt, flight_playback│      │ cross-links + alert strips    │             │
      │                                        │      └───────────────────────────────┤             │
      │                                  (same stream)                       humans approve         │
      │                                                                             │               │
      └──── POST /v1/company/actions ◄──── team-controller ◄──── POST /v1/plans ────┘               │
                                           1 s loop, no LLM, :8410 (profile "team")  ◄──────────────┘
```

Colours, used the same way in every report and both dashboards (`reports/assets/palette.css`): public data blue,
stream/telemetry teal, actions orange, markets/RFPs purple, test stands red, MCP/docs gray, monitor agents green,
coordinator gold, human decision magenta.

| Service | Dir (own git repo) | Ports | README |
|---|---|---|---|
| Mock match server | `server-impl/` | 8100 (`/swagger`, `/redoc`, `/mcp`) | [server-impl/README.md](server-impl/README.md), [API_NOTES.md](server-impl/API_NOTES.md) |
| mission-control | `mission-control/` | API 8200, UI 8201 | [mission-control/README.md](mission-control/README.md) |
| agent-ops | `agent-ops/` | API 8300, UI 8301 | [agent-ops/README.md](agent-ops/README.md) |
| team-controller + flight code, twin, astro | `team-sample/` | 8410 | [team-sample/README.md](team-sample/README.md) |

## Prerequisites

- Docker Engine with the compose plugin (v2). Ports 8100, 8200, 8201, 8300, 8301, 8410 free.
- `curl` and `python3` (the bootstrap script uses them).
- For running tests or tools outside Docker: Python 3.12+ with `uv`, Node 22.
- Practice LLM: an OpenAI-compatible server on the host at `:8080` (model `qwen4-35b-a3b`). It takes ONE request
  at a time, so run only one agent-ops. Match day: an Anthropic API key instead.

## Quickstart (practice, against the mock)

```bash
docker compose up -d --build server-impl         # mock match server first
scripts/bootstrap_team.sh --name "Our Team"      # registers ONCE, writes SPACERACE_API_TOKEN to .env
docker compose up -d --build                     # server-impl, mission-control, agent-ops
docker compose --profile team up -d --build team-controller   # 1 s control loop, same token
```

| What | URL |
|---|---|
| mission-control dashboard | http://localhost:8201 |
| agent-ops dashboard | http://localhost:8301 |
| controller status | http://localhost:8410/v1/status |
| mock server Swagger | http://localhost:8100/swagger |
| reports | `xdg-open reports/index.html` |

One token drives all three services: mission-control and the team-controller both read `SPACERACE_API_TOKEN`, and
agent-ops reads only mission-control and hands plans to the controller. Per-service auto-registration is off by
default, because it would create a second company. `bootstrap_team.sh` also warns when a Docker volume still holds
data for a different company; `--reset-team-volumes` clears the mission-control, team-controller and agent-ops
volumes (never the server's). Other modes: `--token sr-...` (someone else registered), `--adopt-mission-control`
(reuse the token a running mission-control already has).

Practice drills: `scripts/speed_check.sh 10 45` runs the mock at 10x for 45 s, prints whether every service keeps
up, and restores 1.0. Admin endpoints (pause, step, reset, force an RFP) are in `server-impl/API_NOTES.md`.

## Match day: point at the real server

The Captain registers once, the moment the URL and passcode drop:

```bash
scripts/bootstrap_team.sh --url https://<match-host> --passcode <event-passcode> --name "<Team name>"
curl -s https://<match-host>/v1/health        # default_match_ticks, tick_ms: 10,080 x 1000 ms = match ends ~13:18
```

The script writes `SPACERACE_API_URL` and `SPACERACE_API_TOKEN` to `.env`. Share `.env` as a file, not in chat.
Teammates with their own machine run `scripts/bootstrap_team.sh --url https://<match-host> --token sr-...`.
Then, without the mock:

```bash
scripts/bootstrap_team.sh --url https://<match-host> --token sr-... --reset-team-volumes   # drop practice data once
docker compose up -d --build --no-deps mission-control agent-ops
docker compose --profile team up -d --build --no-deps team-controller
```

Check the mission-control Ingestor view (`streaming`, seq lag 0) before anything else.

## Match day: switch agent-ops to Anthropic

Add to `.env`, then recreate agent-ops:

```bash
AGENT_OPS_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
```

```bash
docker compose up -d agent-ops
```

The provider pill in the agent-ops header should read `anthropic`. Concurrency becomes 4 and budget limits switch to
actual spend ($500 cap). Monitors use Haiku 5.5 (Sonnet 5.5 for survey, negotiator, crash), the coordinator Opus 5.5;
see `agent-ops/config/agents.toml`. The Anthropic path has only been tested with a mocked client.

## Run on a VM instead of a laptop

```bash
scripts/deploy_vm.sh user@vm-host --with-controller          # add --with-server for the mock; --dry-run to preview
```

It installs Docker, rsyncs the repo (no `.git`, `node_modules`, `.venv`, runtime data), copies `.env`, runs compose and
prints the URLs. The services bind 0.0.0.0; firewall the VM or use its tailnet address. The dashboards link to each
other on the same host automatically.

## Tests

```bash
(cd server-impl && .venv/bin/python -m pytest -q)       # or: uv run pytest
(cd mission-control && make test)
(cd agent-ops && make test)
(cd team-sample && uv run pytest)
```

## Layout

```
README.md            this file              PLAN.md / STATUS.md   plan and per-workstream status
docker-compose.yml   whole stack            .env.example          token, URLs, provider (copy to .env)
scripts/             bootstrap_team.sh, speed_check.sh, deploy_vm.sh
reports/             index.html (start here), api-atlas, strategy, durable-intelligence, spec, assets/palette.css
research/            Durable Intelligence research     docs-mirror/   plain-text copy of the public game docs
```

# Swarm Hackathon Prep — Master Plan

Event: "Systems of Intelligence" swarm hackathon, Sat Dec 12 2026, game = "Space Race" (https://mntnview-hack.durableintel.com/).
Team: 4 people. Goal: understand the game fully, have working tools, and a set of viable strategies before kickoff.

Source of truth for the game: `docs-mirror/txt/*.txt` (plain text of all 16 public site pages) and `docs-mirror/html/` (raw HTML).
Key files: `docs_skill.txt` (architecture brief), `docs_protocol.txt` (wire protocol, 9 packet kinds), `docs_actions.txt` (48 actions),
`docs_physics.txt` (white-box physics), `docs_flight-vm.txt` (VM + HITL stands), `docs.txt` (22 endpoints with sample responses),
`quickstart.txt`, `sim.txt`, `resources.txt`, `cb_*.txt` (6 cookbooks).

## Game model (two phases on match day)
1. **Build phase** — Opus (via Claude Code) + humans build infra: ingestor, local physics, flight code, control loop, vehicle designs.
2. **Operate phase** — cheap monitor agents (Haiku/Sonnet on match day) read OUR database, write findings/predictions/opportunities;
   an Opus coordinator ranks options and drafts plans; HUMANS approve important decisions (any single teammate can approve);
   a deterministic 1-tick loop executes approved plans. No LLM in the 1 s loop.

## Repository layout (~/swarm-hackathon)
| Dir | What | Ports |
|---|---|---|
| `server-impl/` | Mock of the organizers' match server. FastAPI, Swagger at `/docs`... NOTE: real game serves ICD docs at `/docs/*`, so Swagger UI lives at `/swagger`, ReDoc at `/redoc`, OpenAPI at `/v1/openapi.json`. REST + WS `/ws/company/stream` + MCP `/mcp`. Scripted rival bot companies. | 8100 |
| `mission-control/` | Team ground segment: WS stream ingestor + HTTP backfill + free-endpoint pollers -> SQLite WAL; query API; React (Vite + TS) real-time telemetry dashboard. | API 8200, UI 8201 |
| `agent-ops/` | Agent orchestration service: monitor agents, coordinator, opportunity board, human plan ideas + approvals, thread viewer, token/budget ledger; React dashboard. | API 8300, UI 8301 |
| `team-sample/` | Sample team code: flight VM scripts (ascent, booster landing, etc.), step_site autonomy, VM linter, local 0.5 s RK4 twin + dispersion sweep, astrodynamics workbench (Kepler/Lambert/azimuth), control-loop daemon. | — |
| `reports/` | Local HTML reports with diagrams (inline SVG or Mermaid via bundled/offline-capable script), color-coded. `reports/index.html` = executive summary + links. | — |
| `research/` | Background research (e.g. Durable Intelligence). | — |
| `docker-compose.yml` | Root compose running all services. Each service has its own Dockerfile. `scripts/deploy_vm.sh` optional VM deploy. | — |

Ports 8000 and 8080 on the host are already in use — never bind them.

## LLM for testing tonight
No Anthropic key. Local OpenAI-compatible server at `http://localhost:8080/v1` (from Docker: `http://host.docker.internal:8080/v1` with `extra_hosts: ["host.docker.internal:host-gateway"]`), model id `qwen4-35b-a3b`.
**It only handles ONE request at a time** -> agent-ops must route every LLM call through a global single-concurrency queue.
agent-ops must have a provider abstraction: `local` (OpenAI-compatible, default tonight) and `anthropic` (Haiku/Sonnet/Opus via `ANTHROPIC_API_KEY`, used on match day), plus a `mock` provider for tests. Model per agent role is config.
Never run two things that call the local LLM at once (other delegates: do not call it at all except the agent-ops builder).

## Clock
Real game: 1 tick per real second = 8.64 simulated hours. Server implements this first (tick_ms=1000), verified, THEN a speed-up flag (`SIM_SPEED` / `TICK_MS` env + admin endpoint) is added and verified.

## Phases (orchestrator launches each delegate; status tracked in STATUS.md)
- **P0 (parallel):** A server-impl · B Durable research · C API atlas report (docs only) · G strategy report draft (docs only)
- **P1 (after A passes its checks):** D mission-control · E team-sample (verify against running server)
- **P2 (after D):** F agent-ops
- **P3:** H integration + UX pass on both dashboards + speed-up verification + exec summary `reports/index.html` + final review; G/C reports updated with anything learned.

## Report requirements (all reports)
- Readable HTML, executive summary at top, self-contained (works offline from file://; inline CSS; diagrams as inline SVG or Mermaid with a vendored copy of mermaid.min.js under reports/assets/).
- Diagrams: architecture diagrams, logical grouping of related endpoints/operations, example workflows for common tasks
  (e.g. build + fuel + launch a rocket: which endpoints/actions in which order, what packets come back).
- Consistent color coding across ALL reports and both dashboards (define once in `reports/assets/palette.css` and reuse):
  - Discovery/public data: blue · Company stream & telemetry: teal · Actions (vehicle/software/fleet): orange ·
    Markets/RFPs/P2P/economy: purple · Test stands (metered $): red · MCP/docs: gray · Agents (monitor): green, coordinator: gold, human decision: magenta.
- State facts from the docs with their source page; label anything invented/estimated as such.

## Conventions
- Python 3.12+ in containers (host has 3.14 + uv). Use `uv` for local envs. Node 22 for React (Vite + TypeScript).
- Each service: README.md (how to run locally and with docker), tests (`pytest` / vitest where sensible), `make dev`/`make test` or equivalent scripts.
- Git: EACH SERVICE IS ITS OWN GIT REPO (no remote/upstream): `server-impl/`, `mission-control/`, `agent-ops/`, `team-sample/` each have their own `.git` (already initialized). Run git commands from inside your service dir (`git -C ~/swarm-hackathon/<svc> ...`). The root repo `~/swarm-hackathon` tracks only PLAN.md, STATUS.md, reports/, research/, docs-mirror/, docker-compose.yml, scripts/ and ignores the service dirs. Commit with moderate frequency (each meaningful milestone, at least every ~30-45 min of work); message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. In the root repo commit only your own paths; if `.git/index.lock` exists, wait and retry. Never force/reset others' work.
- Update `STATUS.md` section for your workstream when you start, at milestones, and when done (what works, how verified, what's left).
- Never present partial work as complete.

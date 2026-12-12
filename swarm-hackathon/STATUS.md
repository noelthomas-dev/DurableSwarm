# Status (each workstream updates its own section)

## A server-impl
DONE (2026-12-11). FastAPI mock match server in `server-impl/` (its own git repo), port 8100, root `docker-compose.yml` service `server-impl`.
Read `server-impl/API_NOTES.md` (per-endpoint table for clients/reports) and `server-impl/README.md` (run, layout, full INVENTED list).

What works (verified):
- All 22 documented endpoints + /SKILL.md, /docs/*, /v1/openapi.json (3.1, 97 schemas, 80 with examples), /v1/schema, /metrics, /v1/gate/*, JSON 404, admin/broadcast plane (team token -> 403), Swagger /swagger, ReDoc /redoc.
- 48 action kinds (pydantic discriminated union, extra=forbid -> 400), 64/tick cap (429), idempotency (deduplicated:true), receipts at next tick boundary.
- Tick engine at 1000 ms wall clock (live test: mean interval within 40 ms of 1000), speed-up via TICK_MS/SIM_SPEED or POST /v1/admin/speed (10x verified), pause/step/reset (new stream_epoch).
- WS /ws/company/stream: single-use 60 s tickets, hello, after_seq replay, live push, stream_lagged, eviction gap, epoch reset, 32-socket cap.
- DSN snapshot metering, HITL stands ($2,000/$750, Semaphore(2), 16 runs/10 ticks, refund table), rate limit.
- Physics: 0.5 s polar RK4 ascent/booster/reentry/descent/docking, Kepler, Lambert, azimuth geometry, 18-front weather, comms tiers, AMM + uniform-price clearing, NEV. Sandboxed Python-subset VM (AST whitelist, op/mem budgets; never exec).
- Quickstart flow via actions: fuel -> upload -> bind -> launch_transit to leo_return reaches orbit, emits flight_playback + first_orbit; booster_asds.py recovers Stage 1. Bad script loses the vehicle.
- MCP at /mcp (+/v1/mcp) on the official mcp SDK v2: 14 tools, 7 resources, architect_ground_segment prompt; verified with the official MCP client (initialize, tools/list, tools/call, resources/list+read, prompts/list) and run_flight_qualification against the container.
- 4 bots (Kourou LEO launcher, Cape market maker, Baikonur RFP bidder, Alcantara pad landlord); 320-tick soak in Docker: all alive, RFP bidder won and delivered RFPs, no errors in logs.

How verified: `cd server-impl && .venv/bin/python -m pytest -q` -> 283 passed (incl. all-48-action smoke) (contract, VM grammar, ascent, autonomy, WS, idempotency, launch e2e, stands, live clock/speed, MCP client, models, astro, economy). `docker compose up -d --build server-impl` then curl health/register/whoami/actions/stream/leaderboard/404/swagger/redoc/admin-403 and an MCP initialize + stand call: all as expected.

Not done / simplified: live off-Earth site autonomy uses a simplified telemetry set (the autonomy stand uses the full simulator); off-Earth industry, power beaming and consortium/P2P settlement rules are INVENTED and only lightly exercised (no dedicated tests for consortium, haulage, mass driver, scan_surface_swathe or interplanetary launch_transit). ICDs are served from the plain-text mirror, not the original Markdown. All numbers the docs do not give are INVENTED (listed in README).
## B durable-research
DONE (2026-12-11).
- Output: `reports/durable-intelligence.html`, `research/durable/FINDINGS.md`, `research/durable/durable_workflow.py` (+ tests), raw pages in `research/durable/raw/`.
- Key result: no public docs/endpoint/SDK for the "Durable Swarm API"; their console says the commercial API accepts no calls. Recommendation: local SQLite workflow store, mirror events to Durable only if the 9:30 starter repo works.
- Verified: 5/5 pytest pass; HTML rendered in headless Chrome. NOT verified: workflow code against a game server (mock or real); anything against a Durable service.
- Left for others: wire `durable_workflow.py` into the control loop (E) / agent-ops approvals (F). Match day: 30-min evaluation of their starter repo.
## C api-atlas-report
DONE (2026-12-11). Files: reports/api-atlas.html, reports/assets/palette.css, reports/assets/mermaid.min.js (vendored 11.4.1), reports/README.md.
Covers: exec summary, architecture diagram, 22-endpoint map (+diagram), 48 actions by domain with fields/costs/confirming packets, 9 packets + hello/stream_lagged, WS reconnect state machine, protocol/errors, costs & quotas, 8 workflow sequence diagrams (bootstrap, first orbit, booster reuse, Lambert transfer + lunar site, selling/orderbook, RFP+consortium, second pad+tariffs, cold recovery), physics quick ref, VM cheat sheet, glossary (63 terms), sources.
Verified: headless Chrome via Playwright on file:// -> 12/12 Mermaid diagrams rendered, 0 page errors, 0 console errors, 0 network requests; table counts 22 endpoints / 48 actions / 11 packet rows; no horizontal scroll at 1400px and 390px; filter box works.
Palette for D/F/H: import reports/assets/palette.css; vars --c-<plane>, --c-<plane>-bg, --c-<plane>-rgb; classes .plane-*, .tag-*, .legend/.sw-*, .src, .inferred.
Not done: server-impl/API_NOTES.md did not exist at finish time, so no cross-check against the mock server yet (H should re-check in P3).
UX polish (2026-12-11, on user request): vendored Inter/JetBrains Mono fonts (reports/assets/fonts), type + 4px spacing scale in palette.css, --text-faint raised to pass WCAG AA (contrast_check.py: 96/96 pairs pass, min 5.21), hue reserved for planes (neutral code/badges), physics equations no longer clipped, roomier sequence diagrams. Added §9 plain-English primer (155 physics/engineering/materials terms incl. all 18 commodities and 27 modules) + plain-English lead line on every physics card. Re-verified: 12/12 diagrams, 0 errors, no network, no h-scroll at 1440/390 px; strategy.html and durable-intelligence.html still load cleanly with the new palette.
## G strategy-report
DONE (2026-12-11, docs-only draft; revisit in P3 with live-server learnings).
- `reports/strategy.html` (offline, inline SVG charts/diagram, uses `assets/palette.css` names with inline fallbacks): exec summary + first-30-min opening, game theory, 8 archetypes + matrix + illustrative NEV chart, 17-row opportunity playbook, runtime decision catalog, orchestration plan (roster, cards, approval classes, $500 budget, team roles), risks + pre-match checklist, appendix with all script outputs.
- `reports/agent-orchestration-spec.md`: card + plan schemas, agent roster/triggers, approval policy, budget ledger rules, interfaces and acceptance checks for F (agent-ops).
- `reports/analysis/`: `assumptions.py` (DOC vs ASSUMED constants), econ_launch, econ_macro (incl. Cournot), econ_nev_credit, rfp_auction, orderbook_clearing, llm_budget, timescales, nev_trajectories; `run_all.sh` re-runs all and rebuilds the HTML via `build_strategy.py` + `strategy.template.html`.
- Verified: run_all.sh runs clean; HTML parses, 3 SVGs are well-formed XML, no unfilled placeholders; headless Chrome screenshots at 1100 px and 390 px checked by eye.
- Left / caveats: spot prices, module costs, RFP sizes are ASSUMED (not in docs) -> fill `assumptions.py` from /v1/catalog on match day and re-run. Match horizon may be 10,080 ticks (~2.8 h) per docs_physics; check /v1/health at T+0. Ingestor table names in the spec are proposals; align with D.

## D mission-control
DONE (2026-12-11). `mission-control/` (own git repo, HEAD 6e99b82). Read `mission-control/README.md` (run, env, API, full DB schema, trigger kinds, agent-ops mapping).

What works (verified):
- Backend (FastAPI :8200, same app also on :8201 serving the built UI): WS stream ingestor -> SQLite WAL keyed by (stream_epoch, seq), raw + typed tables for all 9 packet kinds (incl. per-assembly vitals per pulse, flight traces main+booster, geoscan cells). Handles hello epoch reset (and seq restart within the same epoch), eviction gaps, seq jumps and stream_lagged via the GET /v1/company/stream has_more loop, reconnect with 0.5->1->2->5 s backoff and a new ticket each time.
- Pollers for free endpoints only (health, whoami, leaderboard, macro, orderbook, rfps, comms every 5 ticks; listings/contracts every 15; event every 120; catalog once). Each is stored as a time series. /state and /telemetry are never polled: DsnGuard does one cold-recovery pull at bootstrap, epoch reset or a lost gap, inside the free quota only (MC_ALLOW_PAID_DSN=0).
- Query API /api/* (overview, alerts, fleet, flights+traces, markets, contracts, leaderboard, comms, log, surveys, catalog, packets, triggers, schema, read-only POST /api/sql) + push WS /api/live and SSE /api/live/sse. Trigger bus table `triggers` + SQL views v_our_fleet_status, v_rfp_deadline, v_implied_world_supply, v_rival_activity, v_leaderboard_latest, v_now. Agent-ops spec s2 names mapped in README.
- Registration CLI: `python -m mission_control register NAME` / `use-token sr-...`. Config only by env (SPACERACE_API_URL / SPACERACE_API_TOKEN).
- React+Vite+TS dashboard (Recharts), 11 views, live via WS: Overview (KPIs, alerts, deadlines incl. "RFPs we won -> delivery owed"), Fleet, Flights (playback charts), Markets (demand curves + saturation, books, tape, fills), Contracts, Rivals (NEV over time), Comms, Events log (filters/search), Surveys (lat/lon grade grid), Catalog (azimuth corridors), Ingestor. Uses reports/assets/palette.css (vendored copy).
- Docker: root compose service `mission-control` (ports 8200/8201, volume mission-control-data, reaches `server-impl:8100`). Running and healthy now as co_09 "Mission Control (docker)", auto-registered for practice. `make dev` runs without docker.

How verified:
- `make test`: 15 passed. 12 ingestor tests (fake ring + a real WS fake server for drop/reconnect/after_seq/backfill/lagged), 3 poller/API tests.
- `make test-live` against :8100: 30 s at 1x, 46/46 packets contiguous, pulses contiguous, 0 paid DSN. 25 s at 10x (POST /v1/admin/speed), 266/266 contiguous, seq lag 0; speed reset to tick_ms 1000 (health confirmed).
- Container: streams via service name, restart reuses token + resumes cursor with 0 dupes / 0 gaps.
- Real downtime >16 ticks was detected as 2 unrecoverable eviction gaps (178 + 8 seqs; DB row count matches exactly).
- UX: 3 Playwright screenshot rounds at 1600 px (0 page/console errors, no horizontal scroll). Final shots in mission-control/docs/screenshots/. Our test company co_05 flew the starter lifter (orbit + booster recovered), traded, won 2 RFPs and missed both deliveries (scripts/demo_traffic.py, practice only).

Note for E: root commit 5c7eb35 (D) also contains E's `team-controller` block from docker-compose.yml, which was uncommitted in the working tree at the time. Content is unchanged, so E has nothing left to commit there.
Not done / caveats: Surveys grid was only seen with one synthetic geoscan (nobody can scan on the mock yet). Transit/inventory details come from the last cold-recovery snapshot, not live. No transfer-window (Lambert) trigger. Mobile layout not reviewed (desktop only, as briefed). Python is 3.13 locally via uv, 3.12 in the container.
## E team-sample
DONE (2026-12-11). `team-sample/` (own repo, 6 commits). README walks the match-day pipeline: lint -> twin -> sweep -> HITL once -> upload/bind -> launch -> verify.
What works (verified):
- flight_sw/: ascent_v1 (vis-viva SECO, max-Q bucket, gravity turn + loft floor, impact-limited staging), booster_asds_v1 (explicit retrograde, entry burn, profile-tracking landing), reentry, lunar descent, V-bar docking. site_sw/site_fdir_v1 (sel_latched power-cycle first, 245-335 K, lunar-night duty budget, cryo).
- tools/lint_vm.py whitelist linter (`python3 tools/lint_vm.py flight_sw/ascent_v1.py step` -> OK).
- sim/: restricted executor (op/mem/recursion budgets), 0.5 s polar RK4 twin from docs_physics, sweep: 360/360 orbit + 360/360 booster landed (Cape az 45, 60 seeds x payload 0/13.5 t x shear 0/15/30). site_twin surrogate: 7/7 scenarios.
- astro/: Kepler (catalog elements), Lambert (Curtis Ex 5.2), cookbook azimuth value (45.0, 288.83, 3.95), corridor table for 50 spaceports, Moon/Mars porkchops.
- controller/: WS ingest -> SQLite, FIFO receipt matching, launch state machine on the DurableWorkflow interface, deterministic idempotency keys (crash/restart test: propellant bought once), HITL at most once, approved-plans endpoint (POST :8410/v1/plans + plans/inbox; contract in README; matches agent-orchestration-spec s5), relaunch/macro-sell/quotes policy.
How verified: `uv run pytest` -> 49 passed. Real speed (1 tick/s), own company co_07 at Baikonur: cold start -> first orbit 186.7x292.7 km + booster recovered in 16 ticks, $235,774.72 spent (HITL $2,000 + propellant), incl. a 7-tick weather hold. 10x speed (admin API, reset to 1.0 after; verified tick_ms 1000): co_08 Vandenberg, auto destination sso_polar, first orbit + relaunch-1 (build with -62% S1 discount) both recovered boosters; approved plan done; unapproved plan rejected; 5 quote cycles ok. Docker (`--profile team`, `--no-deps`): co_10 Wenchang first orbit in 11 ticks; plan POST from host ran to done; container stopped/removed afterwards.
Server vs docs: no disagreement that looks like a server bug. Server adds fields the docs don't list: action_receipt.data.kind, POST /actions execute_tick / first_seen_tick, whoami stream_epoch / credit_limit_usd / reached_orbit. Controller uses `kind` only as an optional cross-check.
Not done: site FDIR not run on the $750 stand; reentry/descent/docking not flown on the server stand (twin only, ASSUMED start states); macro_sell not exercised live (no export goods); one dev company co_06 used for a single stand comparison run. Left a resting 5 t lox bid (ord-1831, ttl 40) for co_08.
## F agent-ops
DONE (2026-12-11). `agent-ops/` (own git repo, HEAD 616abc8). Read `agent-ops/README.md` (architecture diagram, roster, policy, match-day switch, budget guidance, e2e record, spec deviations).

What works (verified):
- FastAPI :8300 + React dashboard :8301 (same app). Root compose service `agent-ops` (built from HEAD, running, healthy). It reads game data only via mission-control `/api/sql` + `triggers` and hands approved plans to the team-sample controller (`POST /v1/plans`). It never calls `/v1/company/actions`.
- Global LLM priority queue: concurrency 1 for `local` (forced), 4 for `anthropic`. Coordinator/human calls jump ahead of monitors. Timeouts. Queue depth, running agent and max-in-flight show in the dashboard.
- Providers: `local` (qwen4-35b-a3b, JSON mode, thinking off), `anthropic` (official SDK, cacheable system block, effort; mocked-client tests only), `mock`.
- 8 monitor roles + coordinator, configured in config/agents.toml. transfer_window_scout is disabled: no porkchop worker.
- Cards: Pydantic validation; evidence must cite an input `_ref`; actions checked against the server's `/v1/schema`; one repair round fed with the validator error; dedupe by key; approval class computed by policy.
- Plans validated against the controller grammar. Auto / coordinator / standing-order / human / never(CONFIRM) paths. Expiry runs nothing. RFP bid deadlines clamped to the real `bid_deadline_tick`.
- Ledger per call, with would-cost at match-day prices (caching-aware estimate). Soft/hard budget limits.
- Dashboard: opportunity board (EV x urgency, domain colours, countdown, evidence, approve/reject/ask), agents panel, decisions + in-flight receipts, plan ideas, threads (full prompts/outputs), plans, approvals history, budget, standing orders, activity. Urgent-decision beep and notification.

How verified:
- `make test`: 42 passed. Includes spec checks 1, 2, 3 and 5; queue overlap = 0; the approval state machine; providers; budget math.
- Spec check 4, live: 142 qwen calls over 20.6 min, 0 overlapping intervals (SQL over llm_calls).
- E2E with E's controller (unmodified, host :8410, co_09 = mission-control's practice company):
  - card-4428 approved by clicking "Approve & execute" in the UI. plan-4436-01 was accepted by the controller. Receipt "Sealed bid bid-0024 on rfp-0736 ... (bond $235,000 escrowed)" at tick 4438. The receipt shows in agent-ops and in mission-control `action_receipts`.
  - An idea ("publish rideshare listing") went to a coordinator plan, was approved by the coordinator, and returned the receipt "Listed launch_rideshare (lst-0003)".
- UX: 3 Playwright rounds at 1600/390 px, 0 console/page errors, no h-scroll. Finals in agent-ops/docs/screenshots/.
- Docker: container reached mission-control, server-impl schema and the host LLM.
- Would-cost measured ~$4/h (Opus coordinator ~94%), so ~$16 for 4 h.

Side effects on the practice server: co_09 won rfp-0736 and then failed delivery (bond lost). The controller's own first-orbit mission flew co_09's lifter. co_09 has listing lst-0003.

Not done / caveats:
- The Anthropic path has not been run against the real API.
- The docker agent-ops -> team-controller container handoff was not exercised. Compose CONTROLLER_URL=http://team-controller:8410, profile team; the controller must use the same team token as mission-control.
- survey/negotiator/crash agents never fired live (no trigger events).
- No "edit params" on approval.
- qwen plans often fail schema validation even after one repair.
- Docker 29 `host-gateway` resolves to "invalid IP" on this host. Compose maps host.docker.internal to 172.17.0.1 (`HOST_GATEWAY_IP`).
- The running container calls the local LLM continuously; stop with `docker compose stop agent-ops`. Run only one agent-ops at a time.
## H integration-ux-final
DONE (2026-12-11). Entry points: root `README.md` (quickstart + service diagram) and `reports/index.html` (executive summary).

What works (verified):
- One team token. `scripts/bootstrap_team.sh` registers once (or `--token`, `--adopt-mission-control`), writes `SPACERACE_API_TOKEN` (and `SPACERACE_API_URL` for a non-local server) to `.env`, and flags or (`--reset-team-volumes`) clears volumes that hold another company. Compose: team-controller uses `${TEAM_CONTROLLER_TOKEN:-${SPACERACE_API_TOKEN}}`; per-service auto-registration now defaults to off; `CONTROLLER_HTTP_TOKEN` reaches both agent-ops and the controller; `.env.example` added (comments on their own lines: compose reads `KEY=   # text` as the value).
- Full Docker loop on co_09 (practice): `docker compose up -d --build` + `--profile team up -d --build team-controller`, all 4 healthy. Card `card-5481-contracts_scout-01` approved by Playwright clicking "Approve & execute" (`agent-ops/scripts/approve_via_ui.py`) -> plan-5486-01 -> handoff accepted by the Docker controller -> receipt "Sealed bid bid-0025 on rfp-0912 ... (bond $142,500 escrowed)" at tick 5488, visible in the controller (`/v1/plans/plan-5486-01`), agent-ops (`exec.steps[0].receipts`) and mission-control (`action_receipts`, seq 3102). Side effect: co_09 won rfp-0912 and forfeited the $142,500 bond at tick 5700.
- Bug fixed (team-sample 9822e6e): a fresh controller DB on a company that had run the controller reused deterministic idempotency keys; the server deduplicated them and first-orbit waited forever. Keys now carry a per-DB prefix; new test (50 passed). Live: after the fix the fuel batch was accepted (no dedup). first-orbit then FAILED at refuel because co_09's starter lifter is already at leo_return (expected for a reused company).
- 10x speed (`scripts/speed_check.sh 10 45`): ticks 5965..6426; mission-control 462/462 distinct pulse ticks, seq lag 0, 0 unrecoverable; controller within 1-6 ticks of the server, WS connected; agent-ops within 0-9 ticks, LLM queue depth 1-4, max in flight 1, 0 overlaps. Restored: `/v1/health` tick_ms 1000, sim_speed 1.0.
- UX pass, both dashboards as a pair (3 Playwright rounds): same app switcher in both headers (Mission Control | Agent Ops) with badges; mission-control shows an Agent Ops strip (decisions waiting + cards due < 60 ticks), agent-ops shows a Mission Control strip (warning/critical alerts incl. owed deliveries). Both verified live (MC: "Agent Ops 2/3" + strip items; AO: "Mission Control 1" + "Home weather: scrub"). Owed RFP delivery is now a warning from award, critical at <= 60 ticks; forfeited bond stays critical 120 ticks. Peer links fall back to the page's host (works from a VM/tailnet). Agent-ops top bar fits one row at 1600 px; mission-control has a phone layout (scrollWidth 390 at 390 px, was 748). 0 console/page errors. Screenshots: `mission-control/docs/screenshots/` (all views + cross-links.png), `agent-ops/docs/screenshots/` (overview, tabs, mobile, cross-links.png, e2e-*.png from the Docker run).
- `scripts/deploy_vm.sh user@host [--with-server] [--with-controller] [--dry-run]`: shellcheck clean, dry-run checked; NOT run against any host.
- `reports/index.html`: game in 5 lines, 7 conclusions, opening table, risks (10,080-tick horizon first), practice lessons, inline-SVG stack diagram, 4-person runbook 9:30 -> 15:00, cards to every report/dashboard. Headless Chrome at 1400/390 px: 0 errors, 0 network requests, no horizontal scroll. `reports/README.md` updated.
- Review: api-atlas endpoints diffed against the mock's OpenAPI + aliases: every atlas path is served (aliases `/v1/world`, `/v1/public/catalog`, `/v1/p2p/orderbook` return 200). Roster names/models identical in strategy.html, the spec and `agent-ops/config/agents.toml`. Spec got "as built" notes (real table names, plan handoff `POST :8410/v1/plans`, `/api` prefix, transfer_window_scout disabled). No port drift found in the reports.
- Tests: server-impl 283 passed; team-sample 50 passed; mission-control 15 passed (2 live deselected); agent-ops 42 passed; research/durable 5 passed.

Practice facts for the reports (all mock): bonds lost co_05 $288,000 (rfp-0275) + $225,000 (rfp-0277), co_09 $235,000 (rfp-0736) + $142,500 (rfp-0912, H's e2e test). agent-ops: 138/143 cards and 22/27 plans expired undecided.

Not done / caveats:
- deploy_vm.sh never run on a real VM. Anthropic provider still only tested with a mocked client.
- The stack runs as co_09 (adopted from mission-control so its DB stays consistent). Old controller volumes backed up in `.local/volume-backups/` (co_10, and the stuck co_09 DB).
- strategy.html was not regenerated or edited (its numbers are docs-based); practice lessons live in index.html.
- The mock world is at tick ~7000 of `default_match_ticks` 10,080; what the mock does after 10,080 was not checked.
- The running agent-ops calls the local LLM continuously; `docker compose stop agent-ops` to free it.

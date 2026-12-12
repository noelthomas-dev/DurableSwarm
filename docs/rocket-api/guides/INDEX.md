# Space Race site guides: index

Offline copies of the public pages at https://mntnview-hack.durableintel.com. The site's `sitemap.xml` lists 17 pages. The five `/docs/*` spec pages are not copied here because they are the core API docs in `/tmp/srdocs/` (SKILL.md, PROTOCOL_ICD.md, ACTIONS_REF.md, PHYSICS_SPEC.md, FLIGHT_VM_SPEC.md). Site navigation, the footer, the search modal, and travel directions were removed from these copies. The event page also drops the venue address and speaker list.

| File | Source URL | Why it matters to us |
| --- | --- | --- |
| [event-home.md](event-home.md) | https://mntnview-hack.durableintel.com/ | Challenge statement ("the swarm that gets the furthest wins"), day timeline (build 10:30 AM, tools down 3:00 PM, finals 4:30 PM), judges, team size, partner credits. |
| [sim.md](sim.md) | https://mntnview-hack.durableintel.com/sim | Clock rate, starting state, the four enforced server rules, the 6 Earth orbital shells table, and the 5 propellant types with Isp and mixture ratios. |
| [quickstart.md](quickstart.md) | https://mntnview-hack.durableintel.com/quickstart | Five-step runbook: register, MCP setup, starter rocket stage breakdown, exact fuel order, and the first launch batch to `leo_return`. |
| [docs-api.md](docs-api.md) | https://mntnview-hack.durableintel.com/docs | All 22 endpoints with curl/Python/TypeScript examples and responses, the 48-action table, 9 packet kinds, 14 MCP tools and 7 resources, SDK files, and 11 troubleshooting failure modes. |
| [cookbooks.md](cookbooks.md) | https://mntnview-hack.durableintel.com/cookbooks | Index of the six reference builds and their estimated times. |
| [cookbook-stream-ingestor.md](cookbook-stream-ingestor.md) | https://mntnview-hack.durableintel.com/cookbooks/stream-ingestor | Reference SQLite schema plus the WebSocket ingestor (ticket minting, epoch reset, `stream_lagged` backfill, backoff) and a verify script. |
| [cookbook-astrodynamics-workbench.md](cookbook-astrodynamics-workbench.md) | https://mntnview-hack.durableintel.com/cookbooks/astrodynamics-workbench | Launch azimuth and corridor solver, J2000 Kepler propagation from `/v1/catalog`, and a porkchop/Lambert sweep to produce `launch_azimuth_deg` and `tof_hours`. |
| [cookbook-local-rk4-hitl-pipeline.md](cookbook-local-rk4-hitl-pipeline.md) | https://mntnview-hack.durableintel.com/cookbooks/local-rk4-hitl-pipeline | `tools/lint_vm.py`, the local 0.5 s polar RK4 ascent sim, a vis-viva SECO ascent skeleton, and dispersion ranges to test before paying $2,000 for HITL. |
| [cookbook-hybrid-swarm-architecture.md](cookbook-hybrid-swarm-architecture.md) | https://mntnview-hack.durableintel.com/cookbooks/hybrid-swarm-architecture | Two-speed architecture (1 s deterministic loop plus a 15–60 s Claude/Durable strategy loop), a deterministic idempotency-key dispatcher, and mission state machine states. |
| [cookbook-site-autonomy-fdir.md](cookbook-site-autonomy-fdir.md) | https://mntnview-hack.durableintel.com/cookbooks/site-autonomy-fdir | `step_site()` survival priority order, thresholds, and an FDIR controller template that handles all seven autonomy-stand hazards. |
| [cookbook-azure-deployment-runbook.md](cookbook-azure-deployment-runbook.md) | https://mntnview-hack.durableintel.com/cookbooks/azure-deployment-runbook | Dockerfile, ACR build, and Container Apps deploy with exactly one replica, plus the `/status` and live-logs setup for floor judging. |
| [resources.md](resources.md) | https://mntnview-hack.durableintel.com/resources | Partner credit usage guidance, what judges expect at 3:00 PM, and the suggested 4-track team split with time blocks. |

## Facts here that are not in the core API docs

### Match timing and clock
- The match runs at 1 tick per real second (`tick_ms: 1000`), and each tick is 8.64 simulated hours. Build time runs from 10:30 AM (server URL and passcode posted in Discord) to 3:00 PM (submissions close), which is 4.5 hours "on the clock, years in space". [INFERENCE] That is about 16,200 ticks, or roughly 16 simulated years. The exact count is `default_match_ticks` from `GET /v1/health`.
- At 3:00 PM it is tools down and judges walk the floor. Judges pick six finalists by about 3:30–4:00 PM, finalists demo on stage at 4:30 PM next to the live 3D broadcast, and awards are at 5:15 PM. Our stack must keep running through the 4:30 PM finals.

### Winning, scoring, and judging
- "The swarm that gets the furthest wins": launch, escape orbit, return safely, and sustain an autonomous industry. `GET /v1/leaderboard` ranks companies by live NEV. The resources page's strategy track says to "grow company NEV and keep assets healthy into the 4:30 PM broadcast". The NEV formula is in PHYSICS_SPEC.md.
- Floor judging: have cloud logs, local test runs, onboard flight code, and Durable traces open so judges can see the swarm running live. Expose a read-only `/status` endpoint and JSON logs. Keep `az containerapp logs show --follow` open.
- Judges specifically inspect the two-speed boundary: a deterministic fast loop below and durable strategic agents above.
- Teams have up to 5 members, and `POST /v1/register` accepts up to 5. Organizers may hand out pre-allocated `sr-...` tokens instead of registration; check them with `GET /v1/company/whoami`.

### Limits and numbers
- Starter Lifter Mk-I: Stage 1 is 9 × 890 kN = 8,010 kN (eps 16) on 410 t methalox. Stage 2 is 2 × 580 kN = 1,160 kN (eps 78) on 110 t hydrolox. The fairing is 4.8 m × 12.5 m with `max_q_pa` = 54,000 Pa, and the bus has 14 m² of solar and 12 m² of radiator. LEO cargo capacity is 13.5 t.
- Fuel order: buy 415 t LOX, 91 t LCH4, and 16 t LH2. Refuel with 414.1 / 90.2 / 15.8 t. RP-1 does not fit either stage.
- Snapshot limits: 2 free compact pulls per 16 ticks and 1 free full pull per 32 ticks. Each overage full pull costs $2,500–$25,000.
- HITL stands: the flight stand costs $2,000 per run (2 concurrent, 16 runs per 10 ticks). The autonomy stand costs $750 per run. Compile, unknown-program, and azimuth errors return HTTP 400 and cost $0.
- Other caps: 64 actions per batch and per tick; 32 WebSocket sockets per team; HTTP stream backfill `limit` from 1 to 1000; at most 80 blueprints, 48 flight programs, and 32 site programs.
- Local dispersion ranges: `atm_disp` ∈ [0.985, 1.015], `thrust_disp` ∈ [0.99, 1.01], `wind_disp` ∈ [-1, 1]. The quickstart wants a 100% pass across 50 seeds; Azure guidance suggests 100-seed sweeps.
- Site FDIR: the cryocooler should run when ullage exceeds 225 kPa, with 1.15× waste heat going to the bus radiator. The full priority order is in cookbook-site-autonomy-fdir.md.
- Credits: $500 Anthropic (Claude Fable 5.2 and Claude Code), $500 Durable Intelligence API, and $200 Azure. They arrive in Discord at 9:30 AM check-in.

### Recommended architecture
- Deploy the WebSocket ingestor first, on Azure, keyed by `(stream_epoch, seq)` in SQLite WAL or Postgres. Every solver and agent reads from our own store at $0 DSN cost.
- Run two speeds. A deterministic daemon runs every 1 s and handles refuel, weather-clear launches, and quotes. A strategic loop wakes Claude Fable 5.2 through Durable triggers every 15–60 s, or on a crash, geoscan flush, or RFP open.
- Build each `idempotency_key` deterministically from `(mission_id, step_name, target_tick)`.
- Durable mission states are `PLANNED → FUELED → AWAITING_WEATHER → LAUNCHED → IN_TRANSIT → ARRIVED → DEPLOYED`. Advance them only on verified stream packets.
- Optionally expose a small read-only MCP server over our own database so Claude Code can query the full match history.
- Use hosted `/mcp` only for development and spot checks. Run tick loops and ingestion from our own service.
- Deploy to Azure Container Apps with `--min-replicas 1 --max-replicas 1`. Scale-to-zero would drop the WebSocket, and two replicas would race on SQLite. Store tokens in Container App secrets.
- Suggested 4-track split: (1) Infra & Azure, (2) Physics & GNC, (3) Durable + Claude, and (4) Economy & Strategy. Time blocks are in resources.md.
- SDK helpers are served from the match server: `/sdk/quickstart.sh` (offline ICDs into `./spacerace-docs/`), `/sdk/spacerace_client.py`, `/sdk/spacerace_stream_demo.py`, and `/sdk/mcp_server.py`.

# 09 — Runbook by seat

Four seats. One laptop runs Claude Code with `MEGAPROMPT.md` (the **Operator** seat; usually Flight). Everyone else watches their own screen and answers the Operator's questions. Anyone can approve; the Captain breaks ties. **Nobody ever sends `weather_override`.**

## Before T+0 (09:30–10:30)

| When | Who | Do | Check |
|---|---|---|---|
| 09:30 | Captain | Send teammates the `swarm_droplet` key privately; everyone runs `~/swarm-tunnel.sh` and opens http://localhost:8400 | all see the hub |
| 09:30 | all | Join Discord; collect passcode, Anthropic key, Durable token, Azure voucher | |
| 09:35 | Ground | Code freeze check: `matchkit/bin/sync --dry-run` shows nothing to send (or sync now), then `bin/dr 'sha256sum team-sample/controller/*.py playbook/t0.sh'` matches the laptop; `bin/dr 'free -h; df -h /'` | hashes match |
| 09:35 | Flight | On the laptop, the exact code we deploy: `cd ~/swarm-hackathon/team-sample && uv run pytest -q` (69 pass at 03:10 Sat) and `cd ../agent-ops && uv run pytest -q` (44 pass). A broken flight program fails these (rehearsal: a sabotaged PERI_CUT failed the nominal-ascent test). | all pass |
| 09:36 | Ground | Pre-build images (no start): `bin/dr 'COMPOSE_PARALLEL_LIMIT=1 docker compose build mission-control agent-ops team-controller'` | fresh `docker images` times |
| 09:40 | Flight | Dry-run triage on the mock if it still runs: `bin/dr 'python3 playbook/catalog_triage.py --url http://localhost:8100 --out .local/triage-dry > .local/triage-dry.txt; tail -5 .local/triage-dry.txt'` | prints a verdict |
| 09:42 | Ground | Stop the mock for good: `bin/dr 'docker compose stop server-impl && docker update --restart=no server-impl'` | `docker ps` has no server-impl |
| 09:45 | Agents | Droplet `.env`: `AGENT_OPS_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=…`, `CONTROLLER_HTTP_TOKEN=<paste the output of openssl rand -hex 24>` (.env does no expansion; check with `bin/dr 'test -n "$CONTROLLER_HTTP_TOKEN" && echo ok'`), `CONTROLLER_HITL=` (**empty**), `COMPOSE_FILE`, `COMPOSE_PROFILES=team`. Remove any old `SPACERACE_API_TOKEN`/`SPACERACE_API_URL` lines from practice (bootstrap rewrites them; t0 skips registration only if the URL matches AND whoami accepts the token). Key check: one 5-token Haiku call. | 200 |
| 09:46 | Ground | Tell the channel: "at T+0, t0 wipes the practice volumes of mission-control, team-controller, agent-ops on the droplet" (team rule: say before deleting). If anyone recreates the practice controller before 10:30 and it logs STALE STATE, that is expected. | |
| 09:50 | Captain | Read MEGAPROMPT §1–§4 and docs/03 aloud. Agree: what a CAPTAIN CHECK verdict means (default NO-GO; GO = Operator adds `--accept-check` to bin/t0 and sets CAPTAIN_CHECK = go in the megaprompt), relaunch cap 6, RFP bidder on from T+0 (Captain may switch it off). | |
| 10:00 | Operator | Open Claude Code in `~/swarm-hackathon/matchkit`; paste MEGAPROMPT with the three blanks ready to fill. Terminals: (1) Claude Code, (2) `ssh swarm`, (3) mission-control UI, (4) agent-ops UI. Laptops on power, sleep off. | |

## T+0 → T+10

| T | Captain | Operator (Claude Code) | Ground | Agents |
|---|---|---|---|---|
| 0:00 | reads URL/passcode out loud | fills the blanks, sends the prompt → `bin/t0` | watches `docker compose ps` on the droplet | |
| 0:01 | says the end time out loud (t0 prints health) | reads the verdict | ingestor `streaming`, `seq_lag 0` | |
| 0:02 | hears the verdict (the CAPTAIN CHECK rule was set at 09:50) | reads the verdict and the reason | | |
| 0:04 | | check.sh: fuel ask baseline | | |
| 0:05–0:07 | | flight 1: LAUNCHED → DONE | mission-control Flights page | |
| 0:07 | confirms `rev_per_tick` > 0 | check.sh twice | | |
| 0:08 | | starts agent-ops | | first cards in 2 min |
| 0:10 | RFP check (bidder already on) | skill `rfp-desk` | backup: `scripts/match_backup.sh` at 0:15 | card pass at 0:20 |

## T+10 → end

| Who | Every 5 min | On a trigger |
|---|---|---|
| Operator | skill `status-report` → one message | tripwires (docs/03 §2) with the named skill |
| Captain | reads the status line; answers yes/no questions within 2 min | checkpoints T+30, T+60, T+120, end − 15 |
| Ground | `docker compose ps`, ingestor lag, droplet `free -h` | R8 restarts; backups every 30 min |
| Agents | card pass every 20 min; ledger | R7 |

## After the match (13:18 if it starts at 10:30) and judging (15:00)

Keep everything running. At the table: mission-control (flights, fleet, leaderboard), controller timeline (`/v1/timeline`) and mission history (`/v1/missions/first-orbit`), agent-ops board + ledger, the t0 log, the sweep and HITL evidence, `seq_lag 0 / unrecoverable_gaps 0`. One person talks; the rest keep the stack alive. Script: "deterministic fast loop below (controller, 1 s), strategic agents above (Haiku monitors, Sonnet coordinator), humans approve money; state only advances on verified receipts."

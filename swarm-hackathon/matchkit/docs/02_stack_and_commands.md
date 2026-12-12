# 02 — Our stack and every command you need

All commands below run ON THE DROPLET in `~/swarm-hackathon` with `.env` loaded. From a laptop wrap each one: `matchkit/bin/dr '<command>'` (run bare on a laptop, `docker compose up` would start a laptop container and `$CONTROLLER_HTTP_TOKEN` would expand empty). Replace every `<…>` placeholder before running (unreplaced, the shell reads `<` as a redirect). On the droplet directly: `cd ~/swarm-hackathon; set -a; . ./.env; set +a`.

## Services

```
 match server ──WS + free GETs──► mission-control (ingestor → SQLite; API :8200, UI :8201)
      ▲                                  │ /api/sql + triggers
      │                                  ▼
      │                        agent-ops (Haiku monitors → findings; Sonnet coordinator → memo + draft plans; :8300 API, :8301 UI)
      │                                  │ human clicks "approve"
      │                                  ▼
      └──── POST /v1/company/actions ◄── team-controller (1 s loop, no LLM; :8410)
                                          missions · relaunch cadence · credit · RFP bids · weather · endgame repay
```

| Service | Container | Port (127.0.0.1 only) | State it keeps | Restart cost |
|---|---|---|---|---|
| mission-control | `mission-control` | 8200 API, 8201 UI | volume `<project>_mission-control-data` (SQLite, stream cursor) | resumes from its cursor; > 16 ticks lost → one free cold-recovery pull |
| team-controller | `team-controller` | 8410 | volume `<project>_team-controller-data` (SQLite: missions, batches, store) | warm restart resumes every mission (TESTED); idempotency keys make re-sends safe |
| agent-ops | `agent-ops` | 8300 API, 8301 UI | volume `<project>_agent-ops-data` | cards and ledger survive |
| hub page | (static) | 8400 | — | — |
| server-impl (practice mock) | `server-impl` | 8100 | — | **must stay stopped on match day** |

Teammates reach the UIs through `~/swarm-tunnel.sh` (forwards 8400, 8201, 8200, 8301, 8300, 8100, 8410).

## Daily commands

```bash
playbook/check.sh                                   # one-shot status: ingestor, cash, debt, NEV, rev/tick, buses, fuel ask, controller timeline
curl -s localhost:8410/v1/status | jq '.missions'
curl -s localhost:8410/v1/timeline | jq -r '.timeline[-25:][] | "\(.tick) \(.kind) \(.msg)"'
curl -s localhost:8200/api/health | jq '.ingestor'
curl -s localhost:8200/api/fleet | jq '.assemblies[] | {label, node_id, link_tier, bus_temp_k, health}'
curl -s localhost:8200/api/leaderboard | jq -r '.latest[] | "\(.rank) \(.name) \(.nev|floor) orbit=\(.reached_orbit) asm=\(.assemblies)"' | head -15
curl -s -X POST localhost:8200/api/sql -H content-type:application/json -d '{"sql":"select kind, count(*) n from stream_packets group by 1 order by n desc"}'
docker compose ps
docker compose logs --tail 50 team-controller
```

## Changing the controller

| Change | Steps |
|---|---|
| Config (`playbook/match_overrides.toml`, a new triage) | edit on the laptop, `matchkit/bin/sync`, then `playbook/remerge.sh` on the droplet (merges controller.toml + payload.toml + match_overrides.toml + t0's branch.toml, validates, force-recreates the controller; R10). `--check` validates only. |
| Code (`team-sample/controller/*.py`, `flight_sw/*`) | On the laptop: edit, `cd team-sample && uv run pytest -q`, then `matchkit/bin/sync`. On the droplet: `docker compose build team-controller && CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build --force-recreate team-controller`. The build takes ~1–2 min on the droplet; the controller is down only for the recreate (~2 s). |
| A one-off game action | A plan (below). Never a hand-sent action (R11). |
| Clear a failed flight (after diagnosis) | `curl -s -X POST -H "Authorization: Bearer $CONTROLLER_HTTP_TOKEN" localhost:8410/v1/clear/<mission-id>` |

## Plans: the only way to send a one-off action

```bash
playbook/plan.sh <new-plan-id> '[{"kind":"repay_credit","amount":500000}]' captain     # on the droplet
matchkit/bin/dr playbook/plan.sh repay-1 '[{"kind":"repay_credit","amount":500000}]' captain   # from the laptop
```

`plan_id` must be new for every plan (it is the idempotency root). The controller submits the actions in its own FIFO order and confirms them from receipts; watch the timeline for `plan <id>: done`. TESTED in rehearsal.

## Starting, stopping, restarting

```bash
docker compose up -d --no-deps --no-build mission-control        # ALWAYS --no-deps (otherwise the mock starts)
docker compose up -d --no-deps --no-build agent-ops
CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build --force-recreate team-controller
docker compose stop agent-ops                                    # caps API spend
scripts/match_backup.sh                                          # consistent SQLite copies → .local/backups/
```

Say so in the team channel before restarting or deleting containers (team rule).

New company = empty state: `playbook/t0.sh` wipes the mission-control, team-controller and agent-ops volumes when it registers (or adopts a token). The controller also records company id, server URL and a token fingerprint in its DB and refuses to start on a DB from another company (`STALE STATE` in its log): recover with `playbook/t0.sh --resume --wipe`.

## Rehearsing (never against the real server)

```bash
# a fresh local practice world (on the laptop; server-impl repo)
cd ~/swarm-hackathon/server-impl && DATA_DIR=/tmp/w WORLD_ID=r1 WORLD_SEED=7 BOTS=4 TICK_MS=1000 SIM_SPEED=1.0 \
  .venv/bin/uvicorn server_impl.app.main:app --host 172.17.0.1 --port 18960
# the whole opening in a local repo copy with its own .env (COMPOSE_PROJECT_NAME=rehearsal):
DR_LOCAL=1 DR_REPO=/path/to/copy matchkit/bin/t0 --url http://172.17.0.1:18960 --passcode spacerace --name "Rehearsal"
```

Container names are fixed (`mission-control`, `team-controller`, `agent-ops`), so only one copy of the stack runs per host.

## .env keys on the droplet (values never shown)

`SPACERACE_API_URL`, `SPACERACE_API_TOKEN` (written by bootstrap), `SPACERACE_PASSCODE`, optional `SPACERACE_GATE_PASSWORD`, `CONTROLLER_HTTP_TOKEN`, `CONTROLLER_HITL=` (must be EMPTY: a 0 silently cancels the stand run), `AGENT_OPS_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, `COMPOSE_FILE=docker-compose.yml:scripts/droplet/docker-compose.droplet.yml`, `COMPOSE_PROFILES=team`, `MC_AUTO_REGISTER_NAME=` and `CONTROLLER_AUTO_REGISTER_NAME=` (empty).

---
name: controller-ops
description: Operate the team-controller and the other droplet services during the match - read status and timeline, send a human-approved plan (the only way to send a one-off game action), clear a failed flight, change config (R10), deploy a code fix, raise the relaunch cap, enable the RFP bidder, restart a service, take a backup.
---

# controller-ops

All commands from `~/swarm-hackathon/matchkit`. One-argument `bin/dr '…'` runs a shell line on the droplet (pipes OK); several arguments are passed through exactly (JSON OK). Say in the team channel before restarting anything. Replace every `<…>` placeholder before running a command.

## Read

```bash
bin/dr playbook/check.sh                                                  # the one-shot status
bin/dr "curl -s localhost:8410/v1/status | jq '.missions'"
bin/dr "curl -s localhost:8410/v1/timeline | jq -r '.timeline[-30:][] | \"\(.tick) \(.kind) \(.msg)\"'"
bin/dr "curl -s localhost:8410/v1/missions/first-orbit | jq '.'"           # one mission's history
bin/dr 'docker compose ps; docker compose logs --tail 40 team-controller'
```

Timeline kinds: `mission` (state changes), `hold` (weather, cash, payback skips), `warn` (needs a human), `policy` (relaunch, repay, design), `rfp`, `plan`, `submit`. A line containing `HUMAN:` is addressed to us.

## Send a one-off game action (plan)

```bash
bin/dr playbook/plan.sh <new-plan-id> '<JSON array of actions>' captain
# examples
bin/dr playbook/plan.sh repay-$(date +%H%M) '[{"kind":"repay_credit","amount":500000}]' captain
bin/dr playbook/plan.sh deploy-$(date +%H%M) '[{"kind":"deploy_kit","kit_id":"kit-0007","label":"bus-2"}]' captain
```

Rules: get the Captain's yes first; a new plan id every time; check the action's fields in `/v1/schema` (unknown keys reject the batch); then watch the timeline for `plan … done` or the receipt error. Never `POST /v1/company/actions` directly (R11).

## Clear a failed flight (after diagnosis, R3)

```bash
bin/dr 'curl -s -X POST -H "Authorization: Bearer $CONTROLLER_HTTP_TOKEN" localhost:8410/v1/clear/<mission-id>'
```

## Change config (R10)

Edit `playbook/match_overrides.toml` **on the laptop**, `bin/sync`, then:

```bash
bin/dr playbook/remerge.sh            # --check = merge + validate only
```

remerge.sh always merges t0's `.local/triage/branch.toml` last, so a defaulted NO-GO survives re-merges. Common edits:

| Goal | `match_overrides.toml` |
|---|---|
| RFP bidder off (Captain only; it ships ON from T+0) | `[rfp] enabled = false` |
| Widen RFPs after one clean award (T+60) | `[rfp] max_bidders = 2`, `max_open = 2` |
| Raise the relaunch cap (T+60, flights clean) | `[relaunch] max_missions = 12` |
| More radiator on the next bus (R1 thermal) | `[payload] relaunch_modules = [...]` with one more `radiator` |
| Pin the end tick (health lacks it) | `[relaunch] match_end_tick = <tick>` |
| U8 measured: NEV uplift on a deployed bus | `[relaunch] appraisal_uplift = 0.10` (the measured fraction) |

## Deploy a code fix

```bash
cd ~/swarm-hackathon/team-sample && uv run pytest -q && cd ~/swarm-hackathon/matchkit   # must pass
bin/sync
bin/dr 'docker compose build team-controller && CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build --force-recreate team-controller'
```

The build takes ~1–2 min while the old controller keeps running; the swap takes ~2 s and the controller resumes every mission (warm restart, TESTED).

## Restart / backup

```bash
bin/dr docker compose up -d --no-deps --no-build mission-control           # or agent-ops
bin/dr 'CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build team-controller'
bin/dr scripts/match_backup.sh                                             # every 30 min
```

Never `docker compose up` without `--no-deps` (it would start the practice mock). Never delete a volume during the match.

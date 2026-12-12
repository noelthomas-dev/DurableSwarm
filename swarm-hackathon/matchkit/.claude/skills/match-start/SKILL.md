---
name: match-start
description: Run the Space Race T+0 opening (register once, ingestor, triage, go/no-go, controller) and handle every way it can stop. Use the moment the match URL and passcode exist, or to resume the opening after a fix.
---

# match-start

Run from `~/swarm-hackathon/matchkit`.

## 1. Open

```bash
bin/t0 --url "$URL" --passcode "$PASS" --name "$TEAM"         # normal
bin/t0 --url "$URL" --token "$TOKEN"                         # a teammate already registered
bin/dr playbook/t0.sh --resume                               # registration done; redo triage → controller
bin/dr playbook/t0.sh --resume --accept-check                # every --resume: keep --accept-check if the team's CAPTAIN CHECK rule is GO
bin/dr playbook/t0.sh --resume --no-controller               # stop after writing match.toml (inspect first)
```

t0 never registers when `.env` already holds a token that `whoami` accepts for the same URL. On a new registration (or `--token`) it wipes the three team volumes so no practice state survives; the controller also refuses to start on a DB that belongs to another company/server/token (STALE STATE). The log is `.local/t0-<hhmmss>.log` on the droplet.

## 2. Read the output

| Line | Meaning | Next |
|---|---|---|
| `health: {tick, tick_ms, match_ticks}` | the clock | end time = now + (match_ticks − tick) × tick_ms. Say it. |
| `VERDICT: GO: branch A` | bus on flight 1 | wait for `controller: first-orbit=PLANNED` |
| `VERDICT: CAPTAIN CHECK: …` | t0 applied the 09:50 rule (NO-GO unless --accept-check was given) | give the Captain the reason in one line; no later switch |
| `VERDICT: NO-GO: branch C` | no bus fits the catalog | fly empty; RFP bidder already on from T+0; check at T+10 (skill `rfp-desk`) |
| `T+0 opening done` | controller running | `bin/dr playbook/check.sh` at T+4, T+7 |

## 3. When it stops

| `STOP:` line | Fix |
|---|---|
| `registration failed` | Do not re-run registration blindly. Read the error text. `401`/gate: set `SPACERACE_GATE_PASSWORD` in the droplet `.env` and retry (a 401 created nothing). `registration_locked`: ask organizers. Network error with unknown outcome: check `/v1/leaderboard` for our name before anything else. |
| `.env has no SPACERACE_API_TOKEN` | bootstrap did not write it: see command A below; if a token exists there, `bin/t0 --url URL --token <it>` |
| `schema MISMATCH` | command B below. Look up the action in `/v1/schema`. Fix `team-sample/controller/missions.py` (or `policy.py`) locally → `cd ../team-sample && uv run pytest -q` → `bin/sync` → `bin/dr 'docker compose build team-controller'` → `bin/dr playbook/t0.sh --resume`. If triage says modules items are objects: add `[payload] modules_format = "objects"` to `playbook/match_overrides.toml`, sync, resume. |
| `triage crashed` | `bin/dr 'tail -40 .local/triage.txt'`; fix `playbook/catalog_triage.py`; `bin/sync`; resume. Over 3 minutes: command C below (flight 1 flies empty, no bus). |
| `controller refused a DB from another company (STALE STATE)` | The controller volume holds another company's state (practice). `bin/dr playbook/t0.sh --resume --wipe` (wipes mission-control, team-controller, agent-ops volumes, then redoes triage → controller). TESTED. |
| `controller not answering on :8410` | `bin/dr 'docker compose logs --tail 40 team-controller'`; fix the cause, then `--resume`. |
| `config rejected` | `bin/dr 'cat .local/merge.txt'`: an unknown key or bad TOML. Fix `playbook/match_overrides.toml` or the payload file. |
| `mission-control did not start` / `team-controller did not start` | `bin/dr 'docker compose logs --tail 40 <svc>'`. Common: an old container with the same name → `docker rm -f <name>` (say so in the channel first). |

Commands for the table above:

```bash
# A: what did registration return (token removed); A2: adopt that token without printing it (replace <MATCH_URL>)
bin/dr 'jq "del(.token)" .local/register-response.json'
bin/dr 'playbook/t0.sh --url "<MATCH_URL>" --token "$(jq -r .token .local/register-response.json)"'
# B: which field mismatched, then the real schema of that action (fields, required, an example)
bin/dr 'grep -B2 -A3 MISMATCH .local/triage.txt'
bin/dr playbook/schema_of.sh <action_kind>
# C: emergency config, flight 1 empty, no bus
bin/dr 'printf "[launch]\ndestination_node = \"leo_return\"\npayload_t = 0.0\n\n[payload]\nenabled = false\n" > .local/triage/payload.toml && playbook/remerge.sh'
```

## 4. After the opening

Hand over to MEGAPROMPT §2 (first ten minutes).

# Morning hand-off (written 04:25 Sat 2026-12-12)

## Ready

- **The kit** (`~/swarm-hackathon/matchkit/`, also on the droplet): `MEGAPROMPT.md`, `CLAUDE.md`, `docs/00–09`, 8 skills, `bin/{t0,dr,sync}`.
- **One-command opening:** `bin/t0 --url URL --passcode PASS --name TEAM [--accept-check]`. It registers once, wipes old team state, starts the ingestor, runs triage, applies go/no-go, merges the config, starts the controller, and waits for flight 1 to pass qualification.
- **Droplet:** code synced; team-controller, mission-control and agent-ops images rebuilt with all of tonight's fixes (last sync 03:40). No droplet container was restarted. The practice stack there still runs the old images and practice data; t0 wipes that data at registration.

## What was tested tonight (practice server = MOCK)

| Test | Result |
|---|---|
| Cold run, Haiku operator, megaprompt only | opening 1.9 s, flight 1 in orbit at tick 43, earning by T+4 |
| Fault drill, Sonnet operator, sabotaged ascent | caught in ~15 s, fixed, auto-retry reached orbit 65 s after the failure |
| Site-password-gated world | registration, ingest, flight 1 and revenue all work |
| Final cold run, Sonnet, gated world, updated kit | orbit ~34 s after registration, 13/13 flights, 10 RFP wins, $0 rejected bids |
| Mirror matches: 4 copies of our controller on one world | found 2 money bugs (fixed); after the fixes, copies total $190M vs $142M before |
| Unit tests | team-sample 69 pass, agent-ops 44 pass, mission-control 15 pass |

## Before 10:30 (details: `docs/09_runbook_by_seat.md`)

1. 09:35: run both test suites on the laptop; `bin/sync --dry-run` shows nothing (or sync); confirm the hashes.
2. 09:45: in the droplet `.env`, put a literal `CONTROLLER_HTTP_TOKEN`, leave `CONTROLLER_HITL=` empty, set `ANTHROPIC_API_KEY` and `AGENT_OPS_PROVIDER=anthropic`, and delete the practice `SPACERACE_API_TOKEN`/`URL` lines.
3. 09:42: stop the practice mock (`server-impl`).
4. 09:46: tell the team channel that t0 wipes the practice volumes.
5. 09:50: agree on the CAPTAIN CHECK rule (default NO-GO; GO = `--accept-check`).

## Still unknown (only the real server can answer; see `docs/04_unknowns.md`)

- Real module prices and power (U1) and RFP kinds (U3).
  - Our bidder flies `orbital_delivery`, which is a MOCK name. The real docs only name `commodity_delivery`, which the controller supports but has switched off until the cargo-delivery rule is known.
- Pass gating of compute revenue (U4).
  - MOCK: a full bus earns about $2,400/tick.
  - MOCK: the power-limited flight-1 bus earns about $500/tick.
- Recovered-booster discount (U7). MOCK charged $890k instead of $1.59M. The controller detects a full-price rebuild and switches back to list price.
- NEV appraisal basis (U8).

## Uncommitted (nothing was committed; per your rule, commit only when you ask)

| Repo | Files |
|---|---|
| `~/swarm-hackathon` (root) | 9 |
| `team-sample` | 15 |
| `agent-ops` | 9 |
| `mission-control` | 1 |

The full change log is `playbook/NIGHT_LOG.md`.

# Cold Run 8: dress rehearsal report (Sat 2026-12-12, 03:03 to 03:35)

**Outcome.** The opening worked with no changes: orbit about 34 s after registration and a bus earning by about 39 s. At the last reading (03:34:25, tick 1888) net economic value (NEV, the match score) was $33.8M, 3 compute buses were deployed and all 13 flights had succeeded. One kit step failed: agent-ops (the LLM monitoring service) crash-looped at T+8 until I restored a missing file and rebuilt it.

**Read the money figures with care.** This is the practice server with no rival teams (`companies 1`). Delivery contracts were uncontested. The NEV is not a forecast.

Assumed known: the matchkit, its services and the match prompt. Terms: a *tick* is 1 s; an *RFP* is a sealed-bid delivery contract. T+0 = 03:03:07.

## 1. Timeline

| Wall clock | Tick | Event |
|---|---|---|
| 03:03:07 | 10 | `bin/t0` run. Registered; verdict GO, branch A (bus on flight 1). Finished in 3.1 s. |
| 03:03:08 | 11 | Controller started. Ascent sweep 400/400 to orbit; $2,000 test stand passed. |
| 03:03:10 | 13 | Flight 1 fuelled. |
| 03:03:27 | 30 | Weather scrub (next clear in 13 ticks); caution again at tick 40. Waited. |
| 03:03:41 | 44 | Flight 1 launched; booster recovered at tick 46. |
| 03:03:46 | 49 | First compute revenue seen. |
| 03:03:48 | 51 | Bus 1 done. Lifter-20 (the 20 t rocket) designed at $1,588,059, same as the starter. |
| 03:04:12 | 75 | First RFP bid. |
| 03:04:16 to 03:07:13 | 79 to 256 | 5 RFPs won and flown. |
| 03:11:07 | 490 | Started agent-ops. It crash-looped. |
| 03:11:42 | ~525 | Rebuilt agent-ops; healthy, provider `anthropic`. |
| 03:12:52 to 03:13:14 | 595 to 617 | Bus 2 built, launched and deployed. |
| 03:20:46 to 03:22:55 | 1069 to 1198 | 5 more RFPs won and flown. |
| 03:24:17 | ~1280 | Database backup; read-only triage re-run. |
| 03:32:46 to 03:33:09 | 1789 to 1812 | Bus 3 built, launched and deployed. |
| 03:34:25 | 1888 | Last reading. |

### Readings

| Tick | NEV | Cash | Credit debt | Revenue per tick |
|---|---|---|---|---|
| 49 | $4.37M | $0.08M | $0.83M | 872 (5 s window) |
| 324 | $17.72M | $4.66M | $0 | |
| 627 | $18.32M | $0.08M | $2.43M | 3,453 |
| 1208 | $30.99M | $2.38M | $0 | 3,448 |
| 1513 | $32.04M | $3.43M | $0 | 3,449 |
| 1815 | $33.43M | $0.09M | $2.24M | 5,964 |
| 1888 | $33.85M | $0.17M | $1.90M | not measured |

- **RFPs:** 10 won, awards totalling $20.25M. No rejected bids and no controller warnings.
- **Settlement:** I saw `settled` on 3 of them (rfp-0023, 0029, 0038). I did not check the other 7 one by one.
- **agent-ops:** $0.54 of real API spend after 22 minutes, 0 errors, no draft plans waiting.

### Unknowns (docs/04)

| ID | Result (practice server) |
|---|---|
| U1 modules | compute_cluster $3.5M, 6 t. |
| U2 Lifter-20 price | $1,588,059. |
| U3 RFPs | `orbital_delivery` settles on arrival (3 checked). |
| U4 revenue | Bus 1 earned about 800 per tick against the triage estimate of 1,200 (about 66%). |
| U5 fuel ask | Flat: LOX 235.4, methane 695.5, hydrogen 5564.0 at every check. |
| U6 length | 10,080 ticks; ends about 05:50:58. |
| U7 booster discount on Lifter-20 | Not measured. |
| U8 appraisal | Rough: each bus launch added about $0.3M more NEV than it cost. |
| U9 fields | `credit_debt` and `reached_orbit` present. |
| U10 gate | Site password gate on. |
| U11 rivals | None in this world. |

## 2. Kit commands that failed or needed changing

`bin/t0`, `playbook/check.sh`, `crowding.py` and `match_backup.sh` ran unchanged.

### 2.1 agent-ops crash loop (failed, fixed here)

Command: `bin/dr docker compose up -d --no-deps --no-build agent-ops`. It exited 0, but the container showed `Restarting (3)`.

```
WARNING agent_ops.actions: schema fetch failed (Client error '401 Unauthorized' for url 'http://172.17.0.1:18999/v1/schema'
FileNotFoundError: [Errno 2] No such file or directory: '/app/backend/agent_ops/data/server_schema.json'
ERROR:    Application startup failed. Exiting.
```

There are two causes:
1. `docker-compose.yml` gives agent-ops no `SPACERACE_API_TOKEN`, so the live schema fetch gets 401.
2. The fallback file was missing from the rehearsal copy and the image. `bin/sync` has `--exclude data`, which skips every directory with that name, including this one.

What I did: copied `server_schema.json` from `~/swarm-hackathon` into the rehearsal copy, then ran `docker compose build agent-ops` and `up -d --no-deps --no-build --force-recreate agent-ops`.

Still open: the 401 remains, so agent-ops validates against the bundled practice schema, not the live one.

**Check before the match** (I could not reach the droplet):
`ssh swarm 'ls swarm-hackathon/agent-ops/backend/agent_ops/data/'`

### 2.2 Mid-match triage re-run gives a false alarm

The command in the `triage` skill ran (rc=0) but printed:

```
>>> NO-GO: branch C (compute out of reach)
cheapest flight-1 bus $4,180,000 is $906,982 over cash + pre-orbit credit
```

Two buses were earning at the time. The script always evaluates the flight-1 decision, so it also says `affordable never (no revenue)`. I did not merge its output.

### 2.3 Smaller problems

- `REV_WINDOW=60 playbook/check.sh` reads cash and NEV before the 60 s wait but the leaderboard after it. At 03:07:10 it showed NEV $15.0M next to a leaderboard value of $17.7M.
- The `rfp-desk` query for our awarded RFPs showed settled awards at 03:11 and returned nothing (`n: 0`) at 03:34. Use the controller timeline.
- The `triage` skill measures U8 with `physical_off_earth_assets_value`. It read 0.0 with buses deployed.
- The `status-report` ledger command cuts the output at 600 characters, so it shows no total or budget line.

## 3. Unclear or wrong instructions

- The first-ten-minutes table expects flight 1 at T+4 to T+7. It was finished at T+0:41.
- The T+8 step checks a header pill in a browser. It has no command that would catch a crash loop.
- "Say so in the team channel" names no channel or command. I said it in the chat.
- "Do not foreground-sleep (the harness blocks it)": my foreground `until` loops with `sleep` ran.
- "Ask the Captain" gives no default for most questions. I kept current settings.

## 4. What I would change

In priority order. None of these is tested.

1. Fix the `bin/sync` exclude so `agent_ops/data/` is copied, and check the droplet now.
2. Pass the team token to agent-ops and send it on the schema request.
3. Loosen the "buses first" rule (`[rfp] bus_first_gate_ticks = 600`).
   - It stopped bidding from about tick 256 to 595, and from 1197 to 1789.
   - The first five contracts took about 180 ticks and left cash at $4.66M.
   - With rivals bidding, contracts will be worth less. Test 200 in rehearsal before changing it.
4. Make triage label or skip its verdict after flight 1.
5. Make `check.sh` read `whoami` after the revenue window.
6. Add `docker compose ps` and `curl localhost:8300/api/health` to the T+8 step.

## What I did not do

- **Docs:** I did not read docs 00 or 05 to 09, and read only the first 80 lines of doc 02.
- **Reports to humans:** status updates were shorter than the 6-line format. I did not post the T+2 module-price message or the T+10 unknowns message.
- **Tripwires:** none fired in what I checked. I did not check agent-ops spend against its budget lines (R7).
- **agent-ops UI:** it returned HTTP 200; I did not look at it.
- **Tests:** I ran no unit tests, because I changed no code.
- **After T+31:** no monitoring. The endgame procedure was not exercised.

## Side effects

- Added `agent-ops/backend/agent_ops/data/server_schema.json` to the rehearsal copy (`dress8`).
- Rebuilt the local Docker image tag `swarm-hackathon/agent-ops:latest`.
- Wrote backups and `triage-0324` files under `dress8/.local/`.
- agent-ops used a real Anthropic API key.
- I left the controller, mission-control and agent-ops running.
- I did not edit `~/swarm-hackathon`.

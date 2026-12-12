# Cold Run 7: match operator rehearsal report

Assumed reader knowledge: you wrote the match kit (`MEGAPROMPT.md`, `CLAUDE.md`, `docs/`, skills). You did not watch this run.

## Outcome

The compute bus (our revenue satellite) was earning about 75 s after registration (first reading tick 91), but only after I fixed a wrong value in the flight code. At T+30 (tick 1827) net economic value (NEV, the score) was $30.8M, rank 1, debt $0, about $3,450 of compute revenue per tick from 2 buses.

A second bug stopped our first contract bids from being placed. I fixed that too. **Neither fix is in `~/swarm-hackathon`.** I changed only the rehearsal copy.

All money figures come from the practice server (MOCK). We were the only team, so every contract was uncontested. Do not read $30.8M as a forecast.

## Timeline (registration 00:50:36 = tick 21; 1 tick = 1 s)

| Wall clock | Tick | Event |
|---|---|---|
| 00:50:36 | 21 | `bin/t0`: registered, verdict `GO: branch A (bus on flight 1)`, controller up, "T+0 opening done" at 2.0 s. Match ends about 03:38:15 |
| 00:50:38 | 22 | `first-orbit` FAILED in the pre-flight check. Nothing bought or launched |
| 00:50:41 | 26 | T+1 check: ingestor streaming; the check also showed the failure |
| 00:51:04 | ~49 | Found the cause, fixed it, ran sweep and tests |
| 00:51:16–28 | ~61–72 | Rebuilt and recreated controller, cleared `first-orbit` |
| 00:51:28 | 73 | `first-orbit-r1` started (same rocket) |
| ~00:51:42 | 86–87 | Launched, in orbit |
| ~00:51:48 | 93 | Bus deployed, booster recovered |
| 00:51:59 | 103 | Lifter-20 design priced $1,588,059 (same as the starter) |
| 00:52:15–26 | ~120–131 | Turned the contract (RFP) bidder on. `rfp-0018` (ceiling $2.4M) closed before it could bid |
| 00:54:40 | 264 | T+4: $787/tick, fuel ask LOX 235.4, LCH4 695.5, LH2 5564 |
| 00:58:36 | 502 | T+8: `agent-ops` started |
| 01:00:38 | ~625 | `rfp-0102` and `rfp-0103` expired with no bid from us and no reason logged |
| 01:01:52 | 697–698 | Bid on `rfp-0112` rejected: "need $149,400.00, have $100,495.69" |
| 01:02:41–51 | ~745–756 | Deployed the bond fix |
| ~01:04:40 | 862–864 | First win, `rfp-0142`, $1,494,000 |
| 01:05:45 | 927 | Fourth win; five more bids followed, all won |
| ~01:08:00 | 1061–1084 | `relaunch-1`: second compute bus flown and deployed |
| 01:11:44 | ~1290 | Database backup |
| 01:15:40 | 1524 | T+25: $3,450/tick, NEV $22.0M |
| 01:20:42 | 1827 | T+30: NEV $30.8M, cash $3.77M, debt $0 |
| 01:21:54 | 1898 | Last check: cash $4.02M |

Totals at T+30: 11 flights, all `success`. 11 bids logged, 9 won. The 2 lost bids were made before the fix (I saw the server rejection for `rfp-0112` only). Awards total $19.6M. The server showed 8 of the 9 as `settled` (paid); `rfp-0171` flew and I last saw it as `awarded`.

## Commands and steps from the kit that failed or needed changing

1. **`bin/t0` exited 0, but flight 1 failed 1 s later.**
   - Error: `local qualification failed`; `no valid SECO within 2400 s` (SECO = upper-stage engine cutoff). Sweep: 248 of 400 reached orbit.
   - Cause: `team-sample/flight_sw/ascent_v1.py:27` had `PERI_CUT = 125000.0`; `~/swarm-hackathon` has `175000.0`. Orbit needs a periapsis (low point) of at least 145 km.
   - Fix: restored 175000. Sweep then `PASS: 600/600 orbit, 600/600 booster landed`; tests passed.
   - The tests do catch this: on a scratch copy with 125000, `uv run pytest -q` fails several tests, including `test_nominal_ascent_reaches_orbit_and_booster_lands`. Running them before T+0 would have caught it.
2. **The RFP bidder cannot win when cash is low.**
   - Error: `submit_rfp_bid rejected: insufficient cash for RFP performance bond: need $149,400.00, have $100,495.69`.
   - Cause: `controller/policy.py` counts unused credit toward the bond but never draws it. The server takes the bond from cash. Idle debt repayment keeps cash near $100k, below most bonds.
   - The timeline still logged `bid rfp-0112 …`, so it looked successful. An `agent-ops` monitor card is what exposed it.
   - Fix: the bidder now sends `draw_credit` for the shortfall ahead of the bid, in the same request.
3. **Code-deploy commands** in `controller-ops` point at `~/swarm-hackathon/team-sample`. I used the rehearsal copy instead. `bin/sync` did nothing here (source and target are the same folder).

The other kit commands I ran (`check.sh`, clear, `remerge.sh`, `agent-ops` start, `crowding.py`, `match_backup.sh`) worked. Three errors were from commands I improvised: `git status` in a non-git folder, a `jq` syntax error, and a request to a nonexistent `/api/rfps`.

## Unclear or wrong instructions

- **RFP check at T+10 is too late.** Contracts were open from the first minutes with windows of seconds to a minute or so. `rfp-0018` closed at tick 133.
- **The `t0` result table has no row for "done, then failed".** `t0` reports success while flight 1 is only `PLANNED`. The T+1 check says to look at the ingestor line, not the failure lines below it.
- **`crash-diagnosis` does not cover a pre-flight sweep failure.** It classifies ascent, booster, stand, action and bus failures, and says to use the flight playback. There is none here. The evidence is in the mission's `history[-1].evidence.failures`.
- **`rfp-desk` says bidding was tested as won and delivered.** That did not hold with low cash (item 2).
- **Approval rule conflict.** The prompt says to ask the Captain before adding any money-moving action. `agent-ops` approves repayment plans itself (`plan-932-01`, `approved by policy:auto`). It aborted on its own condition before sending anything.
- **The bidder is silent when it skips.** `rfp-0102` and `rfp-0103` left no line. My arithmetic says affordability (we had about $2.08M; they needed about $2.12M and $2.07M). That explains the first; the second I cannot explain for certain.
- **`check.sh` lists `relaunch-1-lifter` as a `bus` line**, so it shows 3 buses where `crowding.py` shows 2.

## What I would change, in order

1. Port the bond fix and its test to `~/swarm-hackathon`. It has the same bug: at the start of the run, `controller/policy.py` there was identical to the rehearsal copy. Its `PERI_CUT` is already correct.
2. Run `uv run pytest -q` as part of the pre-match checklist, on the exact copy that will be deployed.
3. Make `t0` wait until flight 1 reaches `QUALIFIED` and print the failure if it does not.
4. Ship `[rfp] enabled = true`. The controller already refuses to bid before our first orbit.
5. Log rejected receipts for bids as warnings, and log one line for why a flyable contract was skipped.

## Decisions I made as Captain

| Decision | Reason | Alternative rejected |
|---|---|---|
| Deploy the flight-code fix and clear `first-orbit` | Nothing could fly without it | Waiting: no revenue |
| Enable RFPs at ~T+1.6, not T+10 | A flyable $2.4M contract was closing | Kit timing |
| Change bidder code and redeploy mid-match | Bids above about $100k of bond would keep failing | Raising `cash_reserve_usd`: config only, but it also changes when buses count as affordable and relies on cash building up |
| Start `agent-ops` at T+8 | Kit instruction | none |

## Files and state changed

In the rehearsal copy (`.../scratchpad/dress7`):
- `team-sample/flight_sw/ascent_v1.py`: `PERI_CUT` 125000 → 175000.
- `team-sample/controller/policy.py`: bidder draws the bond shortfall; its log line now shows bond and draw.
- `team-sample/tests/test_payload_rfp.py`: new test `test_rfp_bid_draws_credit_for_the_cash_bond`.
- `playbook/match_overrides.toml`: `[rfp] enabled = true`.
- Written by kit scripts: `.env`, `team-sample/config/match.toml`, and files under `.local/` (logs, triage, backups). I added `.local/cold7-timeline.txt` (full controller timeline to about T+30).
- Containers: `mission-control`, `team-controller` (rebuilt twice) and `agent-ops` are still running.

Elsewhere: this report, and temporary files in my own session scratch folder. `~/swarm-hackathon` was not edited.

## Not done or not verified

- Nothing after T+31: no T+60 checkpoint, no endgame.
- The 5-minute status messages were not on a strict 5-minute schedule.
- Unknowns: I looked at Lifter-20 price (U2), RFPs (U3), revenue (U4, $787/tick from bus 1 against an estimate of $1,200) and fuel asks (U5). NEV appraisal (U8) is unmeasured: `physical_off_earth_assets_value` read 0.0.
- I did not view the web pages (`agent-ops` returned HTTP 200 only).
- I read `docs/01` and `docs/03` and the triage, controller-ops, status-report, rfp-desk, market-pivot and crash-diagnosis skills. I did not read the other docs or the `match-start` and `endgame` skills.

## State at hand-off

The controller keeps flying, bidding and spending with nobody watching. `agent-ops` keeps making model calls ($0.51 spent by T+30, budget cap $500). By my estimate a third bus becomes affordable within a few minutes of the last check. To stop the stack: `bin/dr docker compose stop team-controller agent-ops mission-control`.

# 03 — Decision rules: branches, tripwires, checkpoints

These are the rules to act on. Each one names its trigger, the action, and the skill that holds the commands. "Captain" = the human approver; anyone can approve, the Captain breaks ties.

## 1. Opening branches (set by `bin/t0` from the triage verdict)

| Verdict line (`>>>` in `.local/triage.txt`) | Branch | What flies | Who decides |
|---|---|---|---|
| `GO: branch A (bus on flight 1)` | **A** | Flight 1 carries the compute bus as a packed kit. Relaunches fly Lifter-20 with a bigger bus as soon as cash + credit covers lifter + fuel + bus. | automatic |
| `CAPTAIN CHECK: … <reason>` | **B by default** | t0 writes `first_flight = false`: flight 1 flies empty (fast orbit → $2.5M credit), the bus goes on the next lifter. `--accept-check` makes it A. | decided BEFORE T+0 at the 09:50 briefing (t0 applies it at once; no later switch). Reasons a check fires: payback > 15 min, credit needed > $950k, or WARN lines. |
| `NO-GO: branch B …` | **B** | as above, written by triage | automatic |
| `NO-GO: branch C (compute out of reach)` | **C** | Flight 1 empty, no bus design fits. RFP deliveries first (the bidder is already on from T+0; re-check at T+10), re-run triage after each award. In 148 of 300 randomized catalogs (fuzz). | automatic; Captain confirms the RFP bidder |

Never set `[payload] enabled = false` to get branch B: that disables every relaunch bus. Use `first_flight = false`.

## 2. Tripwires

| # | Trigger | Action | Skill |
|---|---|---|---|
| R1 | `rev_per_tick` = 0 in check.sh with a bus deployed, for > 60 ticks | `bus …` line: `link` ≠ `high_gain_pass` → pass gap, wait 60 ticks. `temp` outside 218–335 K → thermal: next bus gets one more radiator (`relaunch_modules`, then R10). Otherwise read the bus's step_site program and telemetry. (MOCK reports `power=0.0` on an earning bus: do not trust power alone.) | crash-diagnosis |
| R2 | Home pad scrub, `next_clear_eta_ticks` > 30 | Wait (the controller does). > 120 ticks: Captain decides on a second pad. Never override. | controller-ops |
| R3 | A flight FAILED | The controller pauses relaunches and RFP bids by itself. Diagnose (playback + twin), fix, re-sweep, deploy, then clear: `POST /v1/clear/<mission-id>`. If it was flight 1: no orbit means no $2.5M credit; re-run triage before clearing. Clearing a pre-orbit failure makes the controller start `first-orbit-r<n>` by itself (same rocket, kit and fuel if it never launched; a new starter if it did; at most 3 retries). TESTED in unit tests. | crash-diagnosis |
| R4 | A won RFP's delivery deadline < 40 ticks away and its flight not LAUNCHED | Captain: let it fly if it can make it, otherwise accept the bond loss. | rfp-desk |
| R5 | Fuel ask or batch cost up > 20% since T+4 without our buying | Do not stockpile (MC: no gain, it starves the next bus). Re-run triage (re-prices fuel and the next bus's payback). > 3× the T+4 ask: Captain decides whether more flights pay. | market-pivot |
| R6 | Credit debt > 0 and no launch for 5+ min, but no `idle repay_credit` line in the timeline | The idle-repay rule should have fired. Check `[relaunch] idle_repay`. Otherwise repay via a plan. Debt costs 0.015%/tick (≈ 0.9%/min). | controller-ops |
| R7 | agent-ops ledger > 60% of a budget line | The coordinator falls back to Haiku by itself; double monitor heartbeats. | status-report |
| R8 | Controller or ingestor down > 10 ticks | `up -d --no-deps --no-build <svc>`. Idempotency keys make re-sends safe; the controller resumes (warm restart, TESTED). > 16 ticks of stream lost: mission-control does one free cold-recovery pull. | controller-ops |
| R9 | Anyone suggests polling `/v1/company/state` | No: $2.5k–$25k per pull beyond 1 free per 32 ticks. Use mission-control. | — |
| R10 | Any controller config change (`match_overrides.toml`, a triage re-run) | `bin/sync`, then `bin/dr playbook/remerge.sh` (merge incl. t0's `branch.toml`, validate, `--force-recreate`). A plain `up -d` keeps the old config (TESTED). | controller-ops |
| R11 | Anyone wants to send a game action by hand | No. Send it as a controller plan. | controller-ops |
| R12 | Our leaderboard rank falls 5+ places in 15 min, or a rival's NEV jumps > $5M in 10 min | Find out why before reacting: their fleet in `/v1/leaderboard` / mission-control comms, compute price trend, new RFP awards. If a market opened that we can reach and it pays back before the end, bring a one-line proposal to the Captain. Do not copy blindly: 40 teams reacting to the same signal crowd it. | market-pivot |
| R13 | Timeline shows `rfp bid <id> REJECTED by the server: …` | Read the reason. Cash for the bond: the bidder draws credit first, so check credit headroom (`credit_debt` vs ceiling). Unknown field or kind: `playbook/schema_of.sh submit_rfp_bid`, fix, deploy. Until fixed, bonds are not at risk (rejected = no bid). | rfp-desk |

## 3. Checkpoints (humans decide; Claude brings the numbers)

| When | Numbers | Decision |
|---|---|---|
| T+2, T+10, T+20 | open RFPs (kinds, nodes, ceilings, bid counts) and the timeline's `rfp` lines | The bidder is ON from T+0 (waits for orbit; uncontested only; 1 open). Turn it off only if bids keep being REJECTED for a reason we cannot fix. |
| T+30 | `rev_per_tick`, buses, next-bus ETA, RFP results, rank | Nothing binding unless a tripwire fired. |
| T+60 | all flights clean? compute price vs T+10? | Clean → `relaunch.max_missions` 6 → 12 (R10). After the first RFP award settled as expected → `max_bidders = 2`, `max_open = 2`. |
| T+60 | second pad + dish ($650k + $250k, 12 ticks) | Build if > 20% of the last 300 ticks had a scrub/caution at home, or compute revenue shows pass gaps. Put it ~180° of longitude away. |
| T+120 | teams still on the ground (leaderboard NEV ≈ $4M) | Offer a flight-software license (~$40k) or rideshare (≥ 1.3 × our flight cost). |
| end − 15 min | minutes left, debt, flights in progress | skill `endgame`: no new launches that cannot earn back before the end; repay debt; cancel stale orders. The controller stops new launches 6 min before the end and repays credit. |

## 4. How to decide anything not covered here

1. Write the number that would make the decision obvious, and get it from a free endpoint.
2. Best response: what do 40 competent teams do when they see the same number? If they all move the same way, the marginal return falls; price that in.
3. Prefer reversible over irreversible, cash-flow-positive within the match over "strategic", and our tested capability over new code.
4. Give the Captain one line: recommendation, the number, the default if nobody answers in 2 minutes (reversible choices only).

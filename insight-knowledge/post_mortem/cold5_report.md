# Cold Run 5 rehearsal report (sections 0 and 2, through T+10)

## Outcome

Sections 0 and 2 ran end to end in the rehearsal copy, with real elapsed time (00:29:39 to 00:39:56). The T+0 opening succeeded on the first try with verdict GO (branch A: revenue bus on flight 1). Flight 1 reached DONE by tick 43. The compute bus was earning at T+10 (tick 627). Nothing in the kit failed outright. The problems are misleading output, one RFP premise that did not hold, and some unexplained fields. No files under `~/swarm-hackathon` were edited.

Not done: I did not read the docs in `docs/` (the kit says to read them after section 0). I read only the skill files, so the doc content is unchecked. I also did not post messages to humans, since this rehearsal has no team channel. Each "tell the humans" line was prepared in the timeline but not sent.

## (1) Timeline (wall clock, local time, 2026-12-12)

| Wall clock | Tick | Action | Result |
|---|---|---|---|
| 00:29:39 | 22 | Read `date`, listed kit, read `bin/dr`, `bin/t0`, env | Kit present. `DR_LOCAL=1`, `DR_REPO` set |
| 00:29:41 | 23 | `bin/t0 --url http://172.17.0.1:18980 --passcode spacerace --name "Cold Run 5"` | Registered once. `T+0 opening done` at 1.9 s. VERDICT GO (branch A). Log `.local/t0-002941.log` |
| 00:29:51 | 33 | `bin/dr playbook/check.sh` (T+~1) | Ingestor streaming, seq_lag 0. Flight 1 at SOFTWARE_READY → AWAITING_WEATHER |
| 00:29:57 | 38 | Read `.claude/skills/triage` and `.local/triage.txt` | Schema OK. Fuel bill ~$254,089. Bus `leo_return` 12.0 t, $4,480,000. Relaunch Lifter-20 $1,588,059 |
| 00:30:06 | ~50 | Read t0 log, merge output | No errors in log |
| 00:30:15 | ~60 | Read `rfp-desk` and `controller-ops` skills; checked referenced scripts exist | All exist in rehearsal copy |
| 00:33:44 | 265 | `check.sh` (T+4) | Flight 1 DONE at tick 43. Bus `compute-bus-first-orbit` on `leo_return`, link `high_gain_pass`, power 0.0 at this point. rev/tick 889 (5-tick window). Fuel ask 235.4 (unchanged). Lifter-20 price $1,588,059 (ratio 1.0, under 1.2 cap) |
| 00:36:44 | 446 | `check.sh` (T+7) | rev/tick 685 (down from 889). Bus power now 1.0. Compute revenue $320,798 cumulative. Fuel ask 235.4 |
| 00:37:44 | 508 | `bin/dr docker compose up -d --no-deps --no-build agent-ops` | Container created and started. `/health` returned `{"ok":true,"provider":"anthropic","tick":508,"mc_ok":true}` |
| 00:39:46 | 627 | `check.sh` (T+10) | rev/tick 889. Cash $84,735, debt $433,672, NEV $4.77M. Rank 1/1. Ingestor streaming |
| 00:39:56 | 627 | RFP read (`/v1/rfps`) | 2 open RFPs, neither flyable by the controller's kind. All 28 `orbital_delivery` RFPs are expired |

Tick numbers were read from `check.sh` output. The tick at 00:29:39 was 22 (health at registration).

Recommendation at T+10 (for the Captain, not applied): keep `[rfp] enabled = false`. The bidder's configured kind (`orbital_delivery`) has no open RFP. The one open `commodity_delivery` RFP (rfp-0104, leo_return, 40 t, ceiling $900,000) exceeds the 13.5 t cap. The other open RFP is `relay_coverage` at meo_ring, which the bidder cannot fly.

## (2) Commands that failed or needed changing

No command failed. Items that needed a workaround or are misleading:

1. **Bash `sleep` is blocked** in this harness: `sleep 200; date` returned `Blocked: sleep 200 followed by: date -Is ... use Monitor with an until-loop`. Workaround used: `Monitor` with `until [ "$(date +%s)" -ge "$target" ]; do sleep 5; done`. The kit's wait points (T+4, T+7, T+8, T+10) need this pattern. The kit does not mention it.
2. **`bin/t0` exit status.** The shell `exit=$?` after `| tail -80` reports `tail`, not `t0`. Not a kit bug, but a note for anyone who pipes t0: use `set -o pipefail` or drop the pipe.
3. **`bin/t0` "Next" block is misleading.** The output begins with `Next (MATCH: ...)` and lists `docker compose up -d --no-deps --no-build mission-control` and the `catalog_triage.py` command. Both had already run (the output then says `mission-control up`, and `.local/triage.txt` exists). A reader can take this as steps still to do.
4. **t0 log line truncated.** `0.6s match.toml: [payload] PayloadCfg(... 'count': ` is cut mid-line. Cosmetic, but the cut hides the `[relaunch]` fields that were printed in full in the log file.
5. **Leaderboard NEV and whoami NEV differed** at tick 33: whoami `nev` 3,726,584; `/api/leaderboard` `nev` $4,367,525. They agree by tick 265 (4,518,730 vs 4,521,286). The kit does not say which one is canonical for "our NEV at T+10". This needs a decision.
6. **`check.sh` `fuel batch cost ~$256088`** comes from timeline `cash` deltas. I did not verify that figure against receipts. Treat as unverified. (Triage estimated $254,089.)
7. **`check.sh` `rev_per_tick` uses a 5 s window.** Reading moved 889 → 685 → 889 across checks, so single readings are noisy. The kit's U4 step says "rev/tick per bus" without a window length.
8. **Bus `power=0.0` at T+4, 1.0 at T+7.** The kit does not explain what `power_ratio` 0.0 means or whether it matters. Compute revenue was accruing at the time.
9. **RFP premise does not hold at T+10.** `rfp-desk` section 1 says to read open `orbital_delivery` RFPs. In this world all 28 are expired; the open ones are `commodity_delivery` (40 t, over the 13.5 t cap) and `relay_coverage`. The skill has no step for "nothing flyable: keep off".
10. **agent-ops start.** Kit section 2 says "header pill `anthropic`" on :8301. I checked `/health` (JSON) instead, which reported `provider: anthropic`. The header pill was not checked in a browser.

## (3) Instructions that were unclear or wrong

- Section 2, +1: "`first line "ingestor":"streaming","seq_lag":0`". The check.sh output puts the ingestor line second, after the tick line. Harmless, but the wording implies the first line.
- Section 2, +4–7: "timeline `first-orbit: -> LAUNCHED … DONE`". The timeline shows the states as separate lines (`-> LAUNCHED`, `-> ARRIVED`, ..., `-> DONE`), so there is no single line containing `LAUNCHED … DONE`.
- Section 2, +10 RFPs: "skill `rfp-desk`" with no default if no RFP is flyable. The skill says "Recommend ON when at least one open RFP is flyable". That condition was false at T+10, and the kit says nothing about what to do then.
- Section 0, `STOP: triage crashed` path: writes `[payload] enabled = false` and `[launch] destination_node = "leo_return"` into `.local/triage/payload.toml`. Not exercised (triage did not crash), so I cannot say whether it works.
- Rule 3 (`say in the team channel before restarting a container`) was written for restarts. Starting agent-ops (a create, not a restart) needed no channel message. I followed the rule for restarts only. The kit should say which case the rule covers.

## (4) What I would change in the kit

1. **`bin/t0`**: when the opening succeeds, print "done" lines for the steps it ran, not a "Next" block with the same commands. Print the full `[payload]` and `[relaunch]` lines in the log.
2. **`playbook/check.sh`**: state the `rev_per_tick` window in the output (it is 5 s). Add a 60 s window option for U4. Print the source of the fuel-batch cost, or drop the line until verified.
3. **`rfp-desk` skill**: add a T+10 pre-check: count open RFPs by flyable kind. If zero, the default is "bidder stays off, no decision needed", and say so. Add the rule that a `commodity_delivery` RFP above `max_mass_t` is not flyable.
4. **Kit section 0 and 2 waiting**: add the Monitor until-loop pattern for harness-based runs, since foreground `sleep` is blocked.
5. **Decide the NEV source of truth** and state it in `check.sh` (whoami or leaderboard).
6. **Explain `power=0.0`** in the check output, or add a line to `docs/02` on what it means.
7. **Rule 3 wording**: say whether "restart" includes starting a container that was never up.
8. **Section 2, +10**: the instruction "Who is ahead" can be satisfied with the leaderboard read alone. The leaderboard here showed one team (us), so the "top-5 NEVs" line is trivially short in this world. Make the expected output explicit.

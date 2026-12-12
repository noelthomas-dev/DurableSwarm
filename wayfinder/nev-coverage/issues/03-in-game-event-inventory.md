# Every in-game event and who owns it today

Type: research
Status: resolved
Blocked by: none

## Question

What is the complete list of in-game events our company can experience? Cover the nine stream packet kinds and every `event` subtype, pad weather, comms passes and queued commands, the seven site hazards, assembly faults and flight failures, market, RFP, P2P, consortium and tariff changes, DMs and public comms, rival moves, credit, and server pauses, resets and stream gaps.

For each one:

1. What signal detects it today (packet, mission-control trigger kind, poll, or nothing)?
2. Who is its owner today: the controller, a named agent, a teammate, or nobody?
3. What does the owner do: respond, or only report?
4. How often has it fired so far in this match?

The output is the first draft of the coverage matrix at `docs/coverage-matrix.md`, with every gap marked.

Findings go in `../research/03-in-game-event-inventory.md`.

## Answer

Findings: [`../research/03-in-game-event-inventory.md`](../research/03-in-game-event-inventory.md). First draft of the coverage matrix: [`docs/coverage-matrix.md`](../../../docs/coverage-matrix.md), 68 rows in seven areas. Read at ticks 2492 to 2540.

- Signals: mission-control has fired 18 trigger kinds. Four documented kinds never fire on the real server (`event_first_orbit`, `event_booster_recovered`, `event_arrived`, `price_move`). Latch-up, flare or CME, collision risk, lost assemblies, our own NEV drop and the tools-down lock have no ground signal.
- Owners: the controller owns launch missions and credit repayment only; relaunch, RFP bidding, macro selling and quoting are off. The bound site program owns site hazards, and nothing is bound because we have had no assemblies since tick 1730.
- Response: only the site program and the controller respond without a person. Every agent, rfp-watch, weather-watch and ops-console only report. agent-ops has every class behind a human gate; 37 of 40 cards and all 4 plans expired unapproved. All 9 plans that ran were teammates' manual plans.
- Fired so far: 441 events (380 anomalies, 30 impacts, 11 thermal runaways), 7 successful flights and 0 failures, 10 failed receipts, 3 epoch resets with lost gaps, 1627 tariff changes, 4 new RFPs, 1 DM (our own).
- Largest gaps: spent upper stages had no owner; `site_fdir_v1` does not handle the coolant leak that was 172 of 380 anomalies; the fleet-health code is on the host disk and not in the running controller; DMs, order fills, new RFPs and listings have no owner.
- Staged, not live: `site_fdir_v4.py`, `lifter_safe_v1.py`, the controller fleet-health gate and `safe_all.sh` (teammate's knowledge dump, 20:45 UTC). The matrix marks each row they would cover. The dump also adds debris wear (inferred), $183k of automatic peering data fees, and insurance payout as events.
- The live server returns 404 for `/v1/openapi.json` and an HTML shell for `/docs/*`; `/v1/schema` has no enums for event kinds, anomaly codes, weather or contract states. Those lists come from observed data.

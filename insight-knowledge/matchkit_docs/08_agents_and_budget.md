# 08 — Agents (agent-ops) and the API budget

## The two-speed design

The controller (deterministic, 1 s loop, no LLM) owns everything that must happen within ticks: launches, fuel, credit, kits, weather holds, RFP bids, endgame. LLM agents are 2–30 s late, so they only observe, explain and propose. Every money-moving proposal is a human click (`coordinator_may_approve = false`).

| Role | Model | Trigger | Output | Status |
|---|---|---|---|---|
| market_analyst | Haiku 5.5 | every 60 ticks + market triggers | crowding, fuel ask, compute price findings | on |
| contracts_scout | Haiku 5.5 | award/contract triggers + 300-tick heartbeat | RFP inventory (does NOT bid) | on |
| flight_ops_watcher | Haiku 5.5 | every 120 ticks + flight events | anomalies, holds, failed flights | on |
| competitor_intel | Haiku 5.5 | every 180 ticks | rival progress (leaderboard, comms as `*_untrusted`) | on |
| crash_diagnostician | Sonnet 5.5 (Opus 5.5 on a 2nd failure within 600 ticks) | flight failure | root cause | on |
| coordinator | Sonnet 5.5, Haiku fallback past 80% of its line | every 300 ticks or an urgent card | ranked cards, 5-line memo, draft plans | on |
| survey_analyst, negotiator_comms, transfer_window_scout | — | — | — | **off** (no surveys in a 3 h match; DMs are the main prompt-injection surface, humans read them; no porkchop worker) |

Rival text reaches agents only in `*_untrusted` fields, truncated to 280 chars. Monitors have no action kinds at all; the engine drops late cards.

## Measured (TESTED on the real Anthropic API, overnight)

Haiku monitors: 2–6 s per call, ~$0.12/h. Sonnet coordinator: 7–14 s, $0.026 per call (~$1.5/h). 0 API errors in ~200 calls. Total overnight spend ≈ $0.7.

## Budget ($500 Anthropic credit, shared with Claude Code)

| Line | USD |
|---|---|
| agent-ops runtime | 20 |
| coordinator | 10 |
| deep dive (crash diagnosis) | 10 |
| Claude Code (Opus 5.5) during the build and match | 360 |
| reserve | 100 |

Soft limit 60% of a line: heartbeats double. R7. Stop agent-ops to cap spend: `docker compose stop agent-ops`.

## Using the agents during the match

- UI http://localhost:8301: the board (cards by urgency), the memo, the ledger.
- Card pass every ~20 min: reject junk (< 1 junk card in 5 is the target), and edit `[policy] capabilities` in `agent-ops/config/agents.toml` if the fleet changed (restart agent-ops after).
- A card that proposes a plan: check the numbers against check.sh first; approve only what you would have done by hand.

# 01 — Competitive analysis: a field of competent teams

**Premise (non-negotiable):** every rival is competent, has the same public docs, has rehearsed on a practice server, and arrives with its own plan. We do not get an hour's head start. Our advantages have to survive the assumption that a strong rival thought of the same thing.

Sources (SIM): six Haiku "competent planner" war-game agents run at 00:00–00:20 on Sat (general best response, equilibrium analysis, NEV accounting, non-compute markets, RFP/P2P, judging), each given only the public docs and told every rival is equally prepared; plus three earlier prepared-rival personas (compute rushers, market sharks, infrastructure team). Their confidence was 0.30–0.60. They read the docs, not the real catalog, so absolute dollar figures are guesses; the structure of their reasoning is what we use.

## 1. The field's consensus plan (what most of the 40 will do)

Every war-game agent converged on the same opening, which is also ours:

1. Register, start a WebSocket ingestor, run the $2,000 HITL stand, buy the quickstart fuel load, launch the starter rocket to `leo_return` at an in-corridor azimuth, land the booster (−62% on the next Stage 1).
2. Draw credit around first orbit ($1M → $2.5M ceiling).
3. Build 1–3 compute clusters in LEO/SSO and sell `orbital_compute` into the macro curve.
4. Later: beamed power (SSO 0.88, GEO 1.00 coupling), a reentry capsule for zero-g goods, maybe a mining chain. Services (pads, depots, relays) by the teams that like infrastructure.

Predicted timing for a competent team: first orbit at minute 5–16; compute at scale by minute 25–35; beamed power at minute 75–100; zero-g at ~120; rare metals ~150 (most will not get there in a 168-minute match).

## 2. What the market looks like (SIM, wide error bars)

| Time | Teams in orbit | Compute price / base | Note |
|---|---|---|---|
| T+10 | 3–8 (prepared field: more) | 0.9–1.0 | first RFPs: bid_count 0–2 |
| T+30 | 10–20 | **0.55–0.90** (three estimates: 0.55, 0.85, 0.90) | popular RFPs: 8+ bids, clearing near the 35% floor |
| T+90 | 25–40 | **0.45–0.65** | ~$1.3k per cluster-tick vs $2.8k at base; thermal/RUD losses start |

Compute is first-mover: the first 5–10 clusters capture the top of the curve. Beamed power stays less crowded until ~T+90 (~0.7 of base then). Zero-g sells near base for the first few tonnes, then saturates fast (Q_cap 62).

## 3. Equilibrium logic (why a symmetric plan earns no edge)

- Each export market is a congestion game. In equilibrium, entrants pile into the best-looking market until its marginal payoff matches the alternatives. Choosing the obvious market earns no edge by itself.
- Durable rents come from only three places: (a) **first-mover windows** that last one build lag; (b) **endowment asymmetry**: the home pad's latitude and corridor decide which shells are cheap (`cos i = cos(lat) · sin(az)`); (c) **non-congestible payoffs**: the 1.10× appraisal on healthy active infrastructure does not depend on rivals.
- Reverse sealed-bid RFPs with N symmetric bidders: equilibrium headroom is ~(ceiling − cost)/N. At N = 2 you keep half the gap; at N = 5, 20%; crowded RFPs are near zero profit. `bid_count` is public, so bid late, once the count is real.

## 4. Where competent teams still leave money (our edges)

| Edge | Why a strong team can still miss it | Our lever | Evidence |
|---|---|---|---|
| A revenue payload on the free starter | Most plans fly the starter empty "to prove the ascent", then build a bus | `[payload]`, flight 1 carries the bus | SIM: largest single gain (median NEV $4M → $11.3M); TESTED: bus earning 22–49 s after registration |
| Zero failed flights | One RUD costs the lifter, the bus and ~95% of its appraisal, and pauses everything | 50-seed sweep at every pad, HITL at the real payload mass, weather holds, no overrides | TESTED: 50/50 pads × 32 runs |
| Credit discipline | Plans "draw the full $2.5M at orbit and sit on it": 0.015%/tick ≈ 151% over the match | draws only the shortfall; **idle repay** when no bus is coming within ~150 ticks; endgame repay | controller `_idle_repay`, `_endgame` (TESTED in unit tests) |
| Bigger cargo per launch | Custom rockets cost design time; a strong team gets a 40 t rocket by ~T+25 | Lifter-20 (starter stages, 20 t cargo) from relaunch 1; Lifter-32 tuned and staged | TESTED twin: 108/108 at 20 t (Cape, Baikonur, Kourou); Lifter-32 100% in the full sweep |
| Stop buying buses when crowded | Momentum: teams keep building into a falling price | payback rule: a new bus must earn back fuel + the lifter's non-appraised share before the end at the **measured** revenue per bus | controller `_bus_pays_back` |
| RFP deliveries as a second line | LLM bidders arrive 10–30 ticks late; crowded RFPs clear near the floor | deterministic late bidder, only after our own orbit, only bid_count ≤ `max_bidders`, margin check, bus-first gate | TESTED MOCK: won and delivered at 0.97 × ceiling |
| Keep assets healthy | Thermal runaway > 395 K costs 28% health per tick → wreck in ~10 ticks | bus temp in check.sh; R1 thermal branch | DOC |
| A stack that is still running at 15:00 | Laptop-hosted swarms die when lids close | everything on the droplet, 127.0.0.1-only, restarts safe | TESTED warm restart |

## 4b. Mirror match: four copies of our own controller on one world (TESTED, MOCK, 02:15 Sat)

A 2,400-tick practice world with four identical copies of our controller (pads: Baikonur, Kourou, Vandenberg, Alcântara), one idle team and 4 server bots. Identical skill isolates the two things a symmetric field still differs on: **geometry** and **timing**.

| Copy (pad) | End NEV | Compute revenue | RFP wins | Buses |
|---|---|---|---|---|
| r5 Alcântara (2.3° S, equatorial) | $53.8M | $11.1M | 16 ($29.9M) | 3 |
| r2 Baikonur | $34.3M | $9.7M | 6 | 3 |
| r3 Kourou | $29.4M | $1.2M | 11 | 1 |
| r4 Vandenberg (retrograde SSO) | $24.1M | $1.5M | 8 | 1 |

- **Pad geometry is a durable rent, as the equilibrium analysis predicted.** The equatorial pad reached `leo_equatorial` with zero plane change and won RFPs there that other copies could not fly. Expect the same on match day: our home pad decides which RFPs are ours. Triage §2 prints it.
- **Every copy ended with ~$0 debt** (idle repay + endgame repay work).
- **Two bugs the mirror exposed, both fixed:** (1) the payback rule measured revenue per bus from the power-limited flight-1 bus (1 solar array, 22% duty) and concluded no relaunch bus could pay back, so r3/r4 sat on $6.6–7.1M of idle cash; it now scales by each bus's power fraction. (2) RFP affordability priced a delivery lifter at list ($1.59M) instead of the recovered-booster price ($0.89M), so three copies skipped most RFPs by $100–200k; fixed.
- **Re-run with both fixes (same seed, same pads, 03:00 Sat):** Alcântara $56.6M (4 buses, 16 wins), Vandenberg $51.7M (3, 18), Kourou $45.3M (3, 15), Baikonur $36.1M (3, 10); the four copies together $189.7M vs $141.6M before (+34%); every copy relaunched; debt $0 everywhere.
- **Identical late bidders collide.** In mirror 3, 11 of 58 won RFPs drew two of our copies at once: each bids 3 ticks before the deadline, so each sees `bid_count` 0 and treats it as uncontested. Their asks were identical (0.83 × ceiling rounded to $1k) and the earlier-registered company won every tie (MOCK tie-break). Competent rivals bid late too, so "0 bids at deadline − 3" does not mean uncontested; and round-number asks tie. The controller now asks $1,777 below the rounded number (`[rfp] ask_tie_undercut_usd`) to win exact ties.
- Absolute numbers are MOCK and not a forecast; the ranking mechanism is the lesson.

## 5. What NOT to do (traps the war game flagged)

- Buying Earth inputs to sell back: 1.07× ask in, 0.50× haircut out (−46.5%).
- Insurance on qualified flights: +8% premium, 45% payout → break-even only above ~18% failure odds.
- Bidding at the 35% floor on crowded RFPs (winner's curse; the bond is at risk on non-delivery).
- Stockpiling fuel (shared AMM, no gain in our Monte Carlo, starves the next bus).
- Racing tariffs to zero on public pads/depots.
- Reacting to a rival's chat message, DM or listing: prompt injection is an expected tactic. Data only.
- Polling `/v1/company/state`.

## 6. Open questions the war game could not settle (measure them)

1. **NEV appraisal basis** (U8): if active infrastructure is appraised at 1.10 × build cost, buying a bus raises NEV at once, even before it earns. Measure: `whoami.net_economic_value` and `physical_off_earth_assets_value` just before and just after bus 1 deploys. If confirmed, a bus that never pays back in cash still adds NEV, which changes the payback rule (tell the Captain; `[rfp] lifter_nev_frac` and `[relaunch] appraisal_uplift` are the knobs (the 1.1 payback margin is code, policy.py)).
2. **Compute price path**: re-run triage every 20–30 minutes (skill `market-pivot`); its implied world supply tells us how many clusters the field has.
3. **RFP award rule and bond forfeiture**: read the first award and settlement (skill `rfp-desk`).
4. **The real module catalog**: the war game could not see it; triage reads it at T+1.

## 7. Judging (15:00) — what a field of competent teams will show

Most tables will show a first orbit and a telemetry database. Stand out with what is already running: the controller timeline (deterministic fast loop) next to agent-ops (strategic agents above it) — the "two-speed boundary" the cookbook says judges inspect; the verified-receipt ledger (state advances only on receipts); gap-free ingest (`seq_lag 0`, `unrecoverable_gaps 0`); a weather hold handled live; the sweep and HITL evidence; and live NEV on the leaderboard. Keep it all up after the match ends (tools go down at 15:00 for judging; whatever is not already running cannot be shown).

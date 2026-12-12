# 07 — Economics: NEV, credit, crowding, and what the Monte Carlo says

## NEV (DOC)

NEV = cash + escrowed cash + 1.10 × appraised active off-Earth infrastructure (≤ 5% health: 0.05×) + active fleets + stowed kits + recovered boosters + secondary Earth pads + conservative hub stockpiles − credit debt.

- Debt subtracts 1:1. Cash is neutral. Resting P2P orders are neutral until they fill (escrow counts).
- Healthy active off-Earth infrastructure gets a 10% uplift. The appraisal basis is not documented (U8). If it is build cost, buying a bus raises NEV the moment it deploys.
- A wreck keeps 5% of its value. Thermal runaway (> 395 K) costs 28% health per tick: ~10 ticks from healthy to wreck.

## Credit (DOC)

- Ceiling $1.0M before first Earth orbit, $2.5M after. 2% origination on each draw, 0.015% interest per tick on the balance.
- 0.015%/tick = 0.9%/minute = 54%/hour simple. $1M held for the whole match ≈ $1.5M of interest.
- A re-draw costs 2% = 133 ticks of interest. So: **repay whenever the next use is more than ~133 ticks away.** The controller does this (`[relaunch] idle_repay`, `idle_repay_eta_ticks = 150`): it repays from cash above the reserve whenever no launch is spending and the next relaunch bus is not affordable within 150 ticks. TESTED in rehearsal: `idle repay_credit $50,278 (debt $756,044; next bus not within 150 ticks)`.
- The controller draws only the shortfall for a launch, and repays everything in the last 6 minutes.

## Compute revenue (DOC + SIM)

- One compute_cluster = 4.5 PFLOPs at 180 kWe. Base price $620/PFLOP-tick → $2,790/tick per cluster at base, gated by the dish pass (MOCK ~80%).
- Price P = P_base / (1 + 0.65 · Q_world / Q_cap), Q_cap 90 PFLOP-tick rising to ~128 over the match. Q_world is the whole field's output: ~20 clusters (90 PFLOPs) take the price to 0.61 of base, ~40 clusters to 0.43.
- Our payback rule (controller `_bus_pays_back`): a new bus must earn back 1.1 × (fuel + 40% of the lifter's cost) before the end, at today's measured revenue per bus. It stops buses by itself as the field crowds. If U8 shows a deployed bus raises NEV by ~10% of its cost at once, `[relaunch] appraisal_uplift = 0.10` credits that against the launch cost (default 0 until measured).

## Monte Carlo (SIM, `playbook/opening_mc2.py --prepared`, paired seeds, 3,000 runs)

Base case = prepared rivals: rivals in orbit from T+5–25, 75% do compute, our RFP win rate 30%.

| Strategy | Median end NEV | Note |
|---|---|---|
| K: kit on flight 1 | $11.3M | the single biggest gain (start $4M) |
| KC: + relaunch cadence | $12.3M | |
| KC20: + Lifter-20 | $13.9M | |
| **KC20R: + always-on RFP bidder** | **$17.9M** (mean $26M, p90 $51–62M) | the plan |
| GATE: bus-first RFP gate | $17.0M | what the controller runs (bus first, then RFPs) |
| Rivals at T+10–40 | $14–20M | |

Every lever is non-negative in a strong field, but the median gains are small; the upside comes from compute staying uncrowded longer than expected. A slow-rival scenario ($16.5M → $80M) exists in the model but is **not used for planning**.

Not modelled: the 1.10× appraisal effect (U8), idle-repay savings (worth up to ~$1M of interest on a $1M balance), beamed power, RFP kinds other than LEO/SSO delivery.

## RFPs (DOC + SIM)

- Sealed reverse auction: ask 35–100% of ceiling, 10% bond escrowed at submission, `bid_count` public while open, rival asks hidden. Award rule and forfeiture not documented (U3).
- Equilibrium headroom ≈ (ceiling − cost)/N. Our asks: 0.83 × ceiling uncontested, 0.63 contested (prepared-rival SIM: rivals ask 0.85–0.95 uncontested, 0.65–0.80 against 1–2 rivals, all late). Bid at the deadline; only after our own orbit; margin check includes the cargo cost; never above 1,000 km; bus first.
- TESTED (MOCK): won a 4.8 t LEO delivery at $2.33M with 0 rival bids and delivered it; won rfp-0931 at 0.97 × ceiling.

## Fuel (DOC + MOCK)

Starter full load: 415 t LOX, 91 t LCH4, 16 t LH2 (refuel 414.1 / 90.2 / 15.8). Ask = 1.07 × mid × AMM impact (k = 0.00026/t for chemical propellants) × regional multiplier; ≤ 500 t per trade. MOCK fuel batch ≈ $261k. The AMM is probably shared across teams (U5): if 40 teams buy at once, the ask rises; R5 handles it.

## Traps (from the NEV war-game agent)

Buy-then-sell Earth goods loses ~46.5% (1.07× in, 0.50× out). Insurance pays only above ~18% failure odds. Scrapping an active asset turns 1.10× into scrap metal. Anything still in transit at the end may not count; nothing risky in the last minutes.

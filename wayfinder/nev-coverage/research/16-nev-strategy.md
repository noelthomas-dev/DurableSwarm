# 16: Which strategy earns the most NEV from here, unattended?

Ticket: [16-nev-strategy](../issues/16-nev-strategy.md). Read at ticks 3419 to 3475 (about 1:25 to 1:28 PM PST, Dec 12 2026). Nothing was sent to the game. Four free public calls were made (`/v1/market/macro`, `/v1/rfps`, `/v1/p2p/listings`, `/v1/leaderboard`, tick 3419; copies in `/tmp/nev16/` on this Mac). Everything else is mission-control ("MC"), the live `/SKILL.md` ("SKILL", VM `/tmp/research-04/SKILL.md`), the live catalog sample (`/tmp/insight-knowledge/real_server_samples/real_catalog.json`, tick 734) and research 01, 02, 05, 06.

Labels: **[A]** assumption, **[I]** inference, **[T]** the teammates' work. Unlabelled numbers are observed.

## Answers

### 1. Ranking: NEV at tick 10080 per option

Starting point (MC `whoami`, tick 3451): cash $1,118,641 + booster $40,744 + salvage $26,927 = **NEV $1,186,312**. A first bus deploys at tick 3600 **[A]** and has 6,480 earning ticks.

Three columns: the bus is lost inside 50 ticks (the staged gate then stops the ramp, so every plan loses one launch only); every bus lives 1,000 ticks and then dies; every bus lives to the end. Price is the trend case **[A]**: compute averages 0.47× today's $145 and beamed energy 0.64× today's $328 over ticks 3600 to 10080, from extrapolating the supply growth of the last 1,225 ticks (see Evidence, Market). "Weighted" uses survival odds of 25% / 35% / 40% **[A, no data behind them]**.

| Rank | Option | Dies < 50 ticks | Lives 1,000 | Lives to end | Weighted | Main assumption |
|---:|---|---:|---:|---:|---:|---|
| 1 | Beamed-energy ramp, 3 buses (ticks 3600, 4000, 4400) | $0.80M | $1.78M | $11.65M | $5.5M | 2.97 MWh/tick per bus **[I]**, never flown |
| 2 | Mix: staged compute probe, then 2 beam buses | $0.78M | $1.38M | $9.01M | $4.3M | as rows 1 and 5 |
| 3 | Beamed-energy ramp, 2 buses | $0.80M | $1.59M | $8.42M | $4.1M | |
| 4 | One beamed-energy bus | $0.80M | $1.39M | $4.93M | $2.7M | |
| 5 | Compute ramp, 3 buses | $0.78M | $0.57M | $4.21M | $2.1M | 3.15 PFLOP per bus **[A]** |
| 6 | Compute ramp, 2 buses | $0.78M | $0.78M | $3.30M | $1.8M | |
| 7 | One compute probe | $0.78M | $0.99M | $2.29M | $1.5M | |
| 8 | Sell the metals part of the salvage, keep the parts | n/a | n/a | n/a | $1.19M to $1.26M | a buyer exists **[A]**; none did twice |
| 9 | Hold cash | $1.15M to $1.19M | same | same | $1.17M | data-fee leak of $0 to $33K (research 01) |
| 10 | P2P services and software licences | | | | hold + $0 to $10K **[A]** | best seller on the board has $24,971 |
| 11 | RFPs | | | | hold + $0 | none open (see below) |
| 12 | Draw credit and hold it | | | | hold − $0.99M per $1M | 2% + 0.00015/tick to tick 10080 |

- **Beamed energy ranks first** on price (2.3× compute per unit and falling more slowly), not on proof. We have flown six compute buses and no beam bus.
- **Any single launch risks about $0.40M** (NEV falls to about $0.78M to $0.80M if the bus dies early). A beam bus beats holding cash if its chance of living to the end is above about 9%; a compute probe needs about 27% **[I, from the trend prices]**. Our record is 0 of 6 buses alive after 316 ticks.
- **A bus that lives 1,000 ticks pays back only on beamed energy.** Compute at trend price does not recover the launch in 1,000 ticks (it needs about 1,940).
- **RFPs:** all 10 rows in the fresh `/v1/rfps` have `bid_deadline_tick` ≤ 2550; nothing is open. Two rivals hold the only awards (Bluehats, 8090 Inc). The open-ended ones need lunar, Mars or asteroid assets. $0.
- **P2P and licences:** 35 software licences from 13 sellers, 10 rideshares, 6 survey listings. Largest `utility_revenue` on the board: BnL Corp. $24,971, Bluehats $15,900, deepkang $10,150. We have no flown-and-surviving program to sell. A teammate run of $1 contracts is live now (MC receipts, tick 3448, `.local/manual/p2p1usd`); it moves `contracts_completed`, not NEV **[I]**.
- **Salvage:** appraised at $26,927 (about $560/t). At the `leo_return` hub mids (parts $5,670/t, metals $2,362.5/t) the roughly 15.5 t of parts and 32.4 t of metals would be $164K. Two sell attempts drew no bids. `repair_assembly` restores health for $0 from co-located `structural_parts` (`/tmp/srdocs/ACTIONS_REF.md` line 159), and the staged site programs and controller already use repair. **Keep the parts as repair stock for a bus at `leo_return`; offer only the metals**, at a limit above $560/t so a fill can only raise NEV. Upside $0 to $75K **[A]**.
- **Credit:** ceiling $2.5M since we reached orbit (SKILL §3). $1M drawn at tick 3600 and held costs $20K + $972K simple interest by tick 10080. A $400K bridge for 400 ticks costs $32K. We do not need it: cash covers two launches. Use it only to bridge a third launch inside a proven ramp, and repay within 133 ticks' worth of need **[T, their rule in `matchkit_docs/07_economics.md`; the arithmetic checks]**.
- **Launches that fit before 3:00 PM (tick 5757):** 2,282 ticks remain. At 100 ticks per launch plus the full 300-tick gate, deployments fall at ticks 3600, 4000, 4400, 4800, 5200, 5600: six deployed, five fully gated, if the first build starts by tick 3500. With only the 50-tick gate between launches, 15 fit. Cash is the real limit: two launches now (about $0.41M each), a third from revenue around tick 4400.

### 2. What a launch costs in NEV on the day

From our own seven launches (research 01 ledger and leaderboard series, ticks 1352 to 1461):

| | Cash out | Appraised on the day | NEV change |
|---|---:|---:|---:|
| All 7 launches | −2,887,603 | buses 1,044,958 + upper stages +446,774 + booster 40,744 | **−1,355,127** (−$193.6K per launch) |
| Per relaunch, upper stage counted (it sat in `fleet_value` at about $86.6K) | −464,121 | bus 190,872 + stage 86,600 − booster wear 3,820 | **−$190K** |
| Per relaunch, upper stage counted as $0 (all seven died; the staged plan scraps it) | −464,121 | bus 190,872 − booster wear 3,820 | **−$277K** |

- **Fuel is a pure loss**: $110K to $148K per relaunch, mean $128.9K.
- **The lifter is a near-pure loss**: $107.6K to $129.0K, +$4,297 per build; the next one is $133,342 **[I, research 05 fit]**.
- **A bus is appraised at 0.88 × its Earth build price × health** (1.10 × `salvage_value_factor` 0.8). Check: $188,570 at health 0.988 against $216,900 × 0.88 = $190,872. So a deployed kit loses 12% on day one and the rest in proportion to health.
- **The booster loses $3,820 per reuse.**

Next launch **[I]**: fuel $125K **[A, range $103K to $148K]** + lifter $133.3K + kit. Compute probe kit (1 cluster, 4 radiators, 2 arrays): $172,000 import × 0.9 = $154,800, appraised $136,224. Beam kit (frame, 2 transmitters, 1 radiator, 11.6 t): $179,000 × 0.9 = $161,100, appraised $141,768 **[A, our design; the teammates' beam blueprint was not found]**.

| | Cash out | NEV change on the day | Revenue per tick today | Payback if alive at the end | Payback if the bus dies |
|---|---:|---:|---:|---:|---:|
| Compute probe | $413K | −$281K | 3.15 PFLOP × $145.3 = $458 | 613 ticks | 911 ticks |
| Beam bus | $419K | −$281K | 2.97 MWh × $327.8 = $974 | 289 ticks | 435 ticks |

At the trend-average prices those become about 1,300 and 1,940 ticks for compute and 450 and 680 for beam. The 1.25 import markup in the teammates' README does not apply: the six kits were billed at exactly 0.9 × import (research 01).

### 3. Sensitivity of the best two options

NEV at tick 10080, $M. Columns: bus lifetime; rows: price against today, held flat for the bus's life. Today is compute $145.3, beamed $327.8 (MC macro, tick 3471).

**Beamed-energy ramp, 3 buses** (hold cash = 1.19)

| Price | Dies < 50 ticks | Lives 1,000 ticks | Lives to end |
|---|---:|---:|---:|
| Stays ($328) | 0.81 | 2.83 | 18.04 |
| Halves ($164) | 0.79 | 1.37 | 9.17 |
| Quarters ($82) | 0.78 | 0.64 | 4.73 |

**Mix: compute probe, then 2 beam buses**

| Price | Dies < 50 ticks | Lives 1,000 ticks | Lives to end |
|---|---:|---:|---:|
| Stays | 0.79 | 2.32 | 14.70 |
| Halves | 0.78 | 1.12 | 7.50 |
| Quarters | 0.78 | 0.52 | 3.89 |

For reference, one compute probe alone: 0.79 / 1.23 / 3.86 (stays), 0.78 / 1.00 / 2.37 (halves), 0.78 / 0.89 / 1.63 (quarters).

- **Survival dominates price.** Between "dies" and "lives to end" the result moves by a factor of 6 to 22; between "stays" and "quarters" by 4.
- **The losing corner is a ramp of buses that each die at about 1,000 ticks while the price falls**: $0.52M to $0.64M, worse than one early loss. Health below 0.9 at the 300-tick gate must stop the ramp, and repair must work.
- **Compute "halves" is the expected case, not a stress case** (trend average 0.47×; $41 by tick 10080 if supply keeps growing 0.34 PFLOP per tick).

### 4. Standing rules after tools-down, and what stops near the end

Run unattended (no human gate), all by the deterministic controller:

1. **Safe-mode and repair are always allowed**: load shed, loop isolation, conjunction evasion, `repair_assembly` from the `leo_return` parts, scrapping the spent upper stage right after deploy.
2. **Relaunch only on evidence**: the previous bus has passed 300 ticks at health ≥ 0.90 with no overheating, cash after the launch stays ≥ $260K (the configured reserve), and the bus's measured revenue per tick × ticks left ≥ 1.1 × (fuel + lifter + 12% of the kit). One launch at a time.
3. **Kind of bus**: the kind with the higher measured revenue per tick, and only while its price repays the full launch within 1,000 ticks: above $144/MWh for beam, above $134/PFLOP-tick for compute **[I: $428K / (2.97 × 1,000) and $421K / (3.15 × 1,000)]**. Compute is at $145 and falling, so it fails this test soon. Below both, launch nothing.
4. **Two early deaths (inside 300 ticks) end launching for the match.** NEV at that point is about $0.4M.
5. **Credit**: never draw to hold. Draw only the shortfall for a launch that passes rule 2, and repay from the first revenue.
6. **Never sell or scrap an active bus; never sell the parts at `leo_return` while a bus is there.**

Stop in the last stretch:

- **No new build after tick 9000** (beam) or **tick 7600** (compute) **[I]**: a launch then no longer recovers its day-one loss at the expected end prices ($152 and $41), which takes about 670 and 2,350 ticks plus 100 to deploy.
- **Nothing in flight or packed at the end.** The live NEV rule counts "Active Off-Earth Infrastructure (1.10x active placement value)" and "Active Fleets". The local `PHYSICS_SPEC.md` §6 lists "Stowed Kits"; the live SKILL line 360 does not. No doc says an asset in transit or an undeployed kit counts. Treat both as $0 **[I]**; every bus must be deployed by tick 9900.
- **Repay all credit by tick 10000** (debt is subtracted 1:1; a redraw costs 2%).
- **Cancel resting buy orders by tick 10000** only if escrow turns out not to count; the rule says it does, so this is optional.
- **From tick 9900: safe-mode and repair only.**

## Evidence

### Market (MC `macro_snapshots`, fresh `/v1/market/macro`)

| Tick | Compute $/PFLOP-tick | World PFLOP | Beamed $/MWh | World MWh | Beamed capacity |
|---:|---:|---:|---:|---:|---:|
| 2246 | 373.5 | 100.0 | 454.1 | 11.0 | 125.2 |
| 2546 | 254.7 | 219.7 | 427.2 | 24.1 | 126.6 |
| 2846 | 190.8 | 348.5 | 375.6 | 54.7 | 128.0 |
| 3146 | 167.9 | 421.7 | 359.6 | 66.7 | 129.4 |
| 3419 | 165.9 | 433.1 | 359.0 | 67.8 | 130.6 |
| 3446 | 165.0 | 436.5 | 334.5 | 87.5 | 130.7 |
| 3471 | 145.3 | 517.9 | 327.8 | 93.4 | 130.8 |

- Both follow `P = P_base / (1 + 0.65 × Q / Q_cap)` (SKILL §4.3) to the cent.
- Compute supply grew 0.34 PFLOP per tick since tick 2246, beamed 0.067 MWh per tick (0.16 over the last 325 ticks). Trend prices **[A, linear growth]**: compute averages $68 over ticks 3600 to 10080 and ends near $41; beamed averages $210 and ends near $152 (about $140 average at the faster slope).
- Our own supply barely moves either price: 3 MWh on 93 lowers beamed by about $4.

### Output per bus

- **Compute probe: 3.15 PFLOP [A].** 4.5 PFLOP nominal (SKILL §4.3) × the 0.70 duty cap in the staged program. Two arrays give 240 kW × 0.66 sunlit = 158 kW against a 190 kW load, so power alone allows about 0.83. History is worse: a fresh two-cluster bus earned about $758 per tick at ticks 1384 to 1388 (MC `telemetry_pulses`), near 37% of nominal, while it alternated 287 K and 323 K.
- **Beam bus: 1.49 MWh per tick per transmitter [I].** Catalog: `solar_power_transmitter` `power_gen_kw` 420, `power_draw_kw` 12, `heat_gen_kw` 68, `heat_reject_kw` 36, 3.8 t, $68,000. SKILL §4.3: LEO coupling 0.62 × "live geometric eclipse flux", sunlit fraction about 0.66 in LEO; 8.64 h per tick. 0.420 MW × 8.64 h × 0.62 × 0.66 = 1.485 MWh.
- **The catalog does not settle this.** It gives no formula for MWh per tick, no transmit efficiency, and does not say whether gross 420 kW or the bus's surplus power is beamed. If "flux" means the node's `solar_flux` (0.913) the figure is 2.05 MWh. Rough cross-check **[I]**: Bluehats gained about $3.9K per tick from beaming at $447 (research 02), about 8.7 MWh per tick.
- **Appraisal fit**: 1.10 × 0.8 × build price × health, from our six buses. Rivals' assets cannot be decomposed.

### The field has changed since research 02 (fresh leaderboard, tick 3419; MC history)

- 70 companies; we are rank 67. The idle block sits at $4,159,271 (ranks 7 to 19).
- Ad Astra $9.6M (was $2.7M at tick 2382), New Atlantis $9.2M with $7.9M off Earth (first assets at tick 2788), Orbital Foundry $7.8M with $6.3M off Earth, UAV $5.2M with $4.6M off Earth and 23 boosters. Banjo $44.3M, slowing to about $7K per tick.
- Orbital Foundry's NEV ($1.18M) was below its off-Earth assets ($1.85M) at tick 2596, so it was carrying debt **[I]**; it now gains about $16K per tick.
- New Atlantis added $1.8M of assets in 60 ticks while NEV rose $0.5M. Either its assets appraise at or above what it pays, or it earns far more than its size suggests **[I]**. Three public shipyards operate at `leo_return` (deepkang $3,500/t, Bluehats $5,500/t, Albion $18,000/t).

### The teammates' economics **[T]**

- `matchkit_docs/07_economics.md` Monte Carlo (`playbook/opening_mc2.py`): medians of $11M to $18M. Run against the **practice server's** invented numbers (MOCK) and from a $4M start; not usable now.
- `simulations/econ/results.txt` (`econ.py`): a pure model, not run against either server. It assumes a $185K bus, $98K fuel, 1.10× appraisal of build cost, and a start at tick 910. It gives $10.5M for one bus and stop-launching ticks of 6690 to 8780. Its appraisal is too generous (observed 0.88×) and its start is 2,700 ticks earlier than ours; its stop ticks agree roughly with the 7600 to 9000 above.
- `simulations/crowding.py` reads the live macro endpoint; its price rule is the same formula.

### Model

A throwaway script (not kept) computed the tables: NEV = $1,186,312 − Σ(fuel $125K + lifter $133,342 + $4,297 per extra build + kit + $3,820 booster wear) + Σ(output × price × ticks alive) + residual. Residual: 0.88 × kit × 0.9 health if alive at the end **[A]**, $2,071 of salvage if dead. Spent upper stages count $0. Buses deploy at ticks 3600, 4000, 4400. Data fees are ignored.

## Not verified

- Beam output per tick, and that a two-transmitter bus needs nothing else (a ground pass, a target node; the site actuator has a `power_beam_target_node` field).
- Fuel price today. LOX rose from $151/t to $251/t under our own buying; whether that impact has decayed in 2,000 ticks is unknown.
- Whether a bus can live 6,000 ticks. A cool, fault-free bus lost 0.1% to 1.7% health per tick before (research 01, 06); at 0.1% it needs repair every few hundred ticks.
- The amount of parts at `leo_return` (inferred from accepted sell orders) and how much health one tonne restores.
- The survival odds used for the weighted column.

## Questions this raises

1. What does a `solar_power_transmitter` at `leo_return` really deliver per tick? The first 20 ticks of a beam bus answer it; the ranking between beam and compute hangs on it.
2. Does `repair_assembly` from our own `leo_return` parts hold a bus above 0.9 health indefinitely? If yes, "lives to the end" becomes the base case.
3. How do New Atlantis and Orbital Foundry add millions of appraised assets so fast: orbital fabrication from cheap stock (`commission_shipyard_build` at a public shipyard, $3,500/t) appraised at placement value? If so, our 48 t of salvage is raw material for NEV, not scrap.
4. Should the first launch be the beam bus instead of the stand-tested compute probe, given compute pays less than half as much and is falling faster?

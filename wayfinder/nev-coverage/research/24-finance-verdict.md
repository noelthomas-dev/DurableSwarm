# 24: Finance verdict for the last 2,900 ticks

Read at ticks 7187 to 7199 (mission-control SQL, one free `/v1/rfps`). Nothing sent to the game. **[A]** assumption, **[I]** inference; the rest is observed.

| # | Move | Verdict | Numbers |
|---|---|---|---|
| 1 | Another compute repair bus | **NO-GO** | Costs $411K + $186K fee and interest = $597K by tick 10080. Best case (alive to the end, price flat at $82.5) returns $154K appraisal + $341K revenue = $495K. Loses even at 100% survival. |
| 2 | Beam repair bus at `leo_freeflyer` | **NO-GO** | Costs $348K + $157K = $505K. If everything works: $110K appraisal + $446K to $681K revenue, a gain of $51K to $286K. If it fails: about −$450K. Needs 61% to 90% odds; ours are about 15% to 30%. Latest tick it could pay at certainty: 7650 on my price path, 8650 at a flat price. |
| 3 | Sell structural parts at `leo_return` | **GO, as asks only** | The $3,000 bid is gone (no bid at any node at tick 7193). Post 40.1 t at $3,000, raise to $3,400 after tick 8300. Hit any bid at or above the floor: $2,650 now, $2,900 at tick 8000, $3,260 at 9000, $3,640 at 9800. Repay debt with the proceeds the same tick. |
| 4 | Buy parts or avionics | **NO-GO** | $12,050 buys $5K of valuation, on money that costs 45%. The bus holds 13.4 t parts and 3 t avionics: 10 large or 51 small repairs. It has needed one small repair in 300 ticks. |
| 5a | Repay debt from cash | **GO, continuously** | Keep $5K; sweep the rest every 25 ticks. Each $1 repaid now saves $0.43 by the end. Worth about $50K to $70K on the bus's remaining revenue. |
| 5b | Sell metals | **NO-GO below $970/t** | Valued $1,380/t; asks sit at $530 with no bid. |
| 5c | RFP, P2P listing, service | **NO-GO** | No RFP has an open bid deadline. Best listing income on the board all match is about $25K. |
| 6 | Next $350K of credit | **Do not borrow more** | Money borrowed now must return $1.45 per $1 by tick 10080. Nothing here does that at better than even odds. |

## Reasoning

- **Our position (leaderboard, tick 7199):** cash $27,027, debt $940,152, bus and stranded stock $328,756 as infrastructure, inventory $100,915, booster $52,204. NEV −$431,251. NEV fell $10K over the last 156 ticks with the bus healthy.
- **Interest is the whole story.** $141 per tick now, against bus revenue of $144 per tick (measured, $28,614 over ticks 6995 to 7194). Left alone the debt adds about $406K by tick 10080. Any borrowed dollar costs 2% plus 0.015% × 2,880 ticks = 45%.
- **Compute is collapsing:** $130 (tick 6399), $119 (6798), $101 (7098), **$82.5 (7193)**, supply 1,173 PFLOP against capacity near 107. I assume an average near $60 from here **[A]**; the table's best case uses a flat $82.5.
- **Beamed energy is collapsing faster:** $393 (tick 6498), $298 (6798), $199 (7098), **$168 (7193)**; supply went 49 to 423 MWh in 700 ticks against capacity 148. Price path assumed **[A]**: average $110 to the end (supply doubles once more); the generous case is flat $168. One transmitter gives 0.42 MW × 8.64 h × 0.62 × 0.66 = 1.485 MWh per tick **[I]**, so $163 to $249 per tick.
- **Beam success odds [A]:** a one-transmitter kit builds on Earth 0.5 (the two-transmitter kit was refused at tick 4178), it earns as the manual says 0.7 (we have never earned beam revenue), it survives 2,000 ticks 0.3 to 0.5 (today: 1 of 4 alive, after a manual rescue). Product: 0.10 to 0.18; given a launch, 0.2 to 0.35. Expected change about −$260K.
- **A deployed bus is appraised at 0.88 × kit price × health.** Infrastructure rose by exactly $162,360 = 0.88 × $184,500 when `asm-64713` deployed (ticks 6862 to 6898). So a launch gives back 88% of the kit only; lifter, fuel, fee and interest are lost.
- **Selling floor:** price × 0.995 fee × (1 + 0.00015 × ticks left) ≥ valuation. For parts, floor = $3,789 / (1 + 0.00015 × (10080 − tick)); for metals, $1,387 / the same. Other parts asks: $1,995 at `leo_freeflyer`, $2,800 at `leo_equatorial`, none at `leo_return`. If all 40.1 t sold at $3,000 the gain over holding is about $13K.
- **Expected finish on this verdict [I]:** about −$470K to −$600K. That is a loss either way; each launch option makes it worse on expectation.
- **Last stretch:** repay with all cash by tick 10000; no orders that buy; keep the bus on its current program and repair stock.

## What would change the verdict

- A bid for parts or metals at or above the floor: sell at once.
- Proof that a deployed transmitter earns (a rival's public figure is not enough) plus a beamed price back above $300 before tick 7600.

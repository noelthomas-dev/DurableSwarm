# Does the booster's 319 km miss cost NEV?

Type: research
Status: resolved
Blocked by: none

## Question

Our latest booster touched down softly (0.72 m/s) but 319 km from the pad, and the leaderboard still counts 7 boosters recovered.

1. How does the server appraise a recovered booster toward NEV, and does pad error change that value, the refurbishment cost, or whether the booster can fly again?
2. What have our seven recoveries been worth, and what did each cost us?
3. How much NEV per flight would an accurate landing add, if any?

Findings go in `../research/05-booster-miss-value.md`.

## Answer

Findings: [`../research/05-booster-miss-value.md`](../research/05-booster-miss-value.md) (read at ticks 2355–2416).

- **It is not a miss and it costs nothing.** `pad_error_m` is distance downrange from the launch pad. Any touchdown ≤ 3.5 m/s that is 20–680 km downrange is a valid drone-ship (ASDS) recovery, and the server logged ours as "LANDED on ASDS drone ship". The script aims for that corridor by design.
- **Appraisal:** a stored core counts in NEV as `earth_pads_and_boosters_value`. Observed value is $63,663 after the first flight, falling $3,820 per reuse (6 points of wear). It also cuts the next lifter build by $71,621, shrinking $4,297 per reuse. Pad error (319–540 km), touchdown speed and peak g change neither. There is no refurbishment fee, and reuse was never refused.
- **Our seven recoveries:** worth about $406,000. Six cores were consumed by rebuilds and saved $365,268 of cash against a full lifter price of $179,180 (inferred from receipts). The seventh is in NEV now at $40,744.48. Only one core is ever in stock; "7 recovered" is a lifetime count. Cash cost per recovery was $0; the price is about 37 t of Stage 1 propellant held back.
- **Value of an accurate landing: $0 per flight.** No rule or observation pays for landing nearer the pad. A pad landing would need a boostback of roughly 2.4 km/s and risks landing 1.5–20 km out, which is in neither zone and loses the core (inference; we have no pad-landing sample).
- **Consequence for the map:** booster accuracy is not a reason to build a flight-script improvement loop.
- **Found on the way:** the live controller has `lifter_nodiscount:bp_starter_lifter_mk1 = true` because it looks for "recovered booster" in a receipt that says "reused matched landed Stage-1 booster core". It prices the next lifter about $45,800 too high. Not changed.

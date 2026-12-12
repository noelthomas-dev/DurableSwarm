# Which strategy earns the most NEV from here, unattended?

Type: research
Status: resolved
Blocked by: none

## Question

At 1:20 PM (tick about 3,300 of 10080) we have $1.12M cash, nothing off Earth, and tools-down at 3:00 PM with the human gate still on.

1. For each option open to us, what NEV does it produce at tick 10080, with the assumptions stated: hold cash; a compute probe and ramp; a beamed-energy bus; a mix; RFPs; P2P services and licences; selling salvage; drawing credit.
2. What does a launch really cost in NEV on the day it happens (cash out against what the server appraises), and how much revenue pays it back?
3. Which strategy ranks first, and how sensitive is that to survival odds and to the compute and beamed-energy prices?
4. What standing rules should run after tools-down, and what should stop in the last stretch before tick 10080?

Findings go in `../research/16-nev-strategy.md`. This feeds "Which NEV engine do we commit to?".

## Answer

Full findings: [16-nev-strategy](../research/16-nev-strategy.md) (ticks 3419 to 3475; nothing sent to the game).

1. Hold cash ends at $1.15M to $1.19M. Expected NEV with assumed survival odds (25% early loss, 35% 1,000 ticks, 40% to the end) and trend prices: 3 beam buses $5.5M, compute probe then 2 beam buses $4.3M, one beam bus $2.7M, 3 compute buses $2.1M, one compute probe $1.5M.
2. No RFP is open (all bid deadlines ≤ tick 2550). Licences and P2P are worth under $10K. Credit held to the end costs 99% of principal. Keep the salvage parts for free repairs; offer only the metals.
3. A launch costs about $413K cash and $281K of NEV on the day (history: −$193.6K per launch with the upper stage counted, −$277K without). A bus is appraised at 0.88 × build price × health.
4. Payback at today's prices: compute probe 613 ticks ($458/tick), beam bus 289 ticks ($974/tick, output inferred and never flown).
5. Compute fell to $145 (supply 518 against capacity 103) and trends to about $41; beamed is $328 and trends to about $152.
6. Survival matters more than price: a ramp whose buses each die at 1,000 ticks ends at $0.5M to $2.8M; one that lives ends at $4.7M to $18M. Any single early loss leaves about $0.79M.
7. Six gated launches fit before 3:00 PM by time; cash allows two now and a third from revenue.
8. Standing rules: safe-mode and repair always; relaunch only after 300 healthy ticks, with the reserve intact and a positive payback; two early deaths end launching; no new build after tick 9000 (beam) or 7600 (compute); everything deployed by tick 9900; all credit repaid by tick 10000.

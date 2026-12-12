# Where did our NEV go?

Type: research
Status: resolved
Blocked by: none

## Question

We started with $4M. `whoami` showed NEV $2.38M and cash $1.11M at tick 1503, then NEV $1.19M and cash $1.13M at tick 2231, with off-Earth assets appraised at about $27K and $203K of orbital compute revenue to date.

1. Which spends, losses, wrecks, sales and fees account for the drop from $4M?
2. What happened to our assets between ticks 1503 and 2231, when NEV halved while cash stayed flat?
3. What do we hold now, and how is each holding appraised toward NEV?
4. Is anything still losing NEV right now, and at what rate per tick?

Findings go in `../research/01-where-did-our-nev-go.md`.

## Answer

Full findings: [../research/01-where-did-our-nev-go.md](../research/01-where-did-our-nev-go.md). Read at tick 2632.

1. NEV is $1,192,229: cash $1,124,558, one booster $40,744, salvage $26,927, no debt. From $4M: propellant −$876,391, six lifter rebuilds −$709,812, six compute-bus kits −$1,301,400, data fees (`dsn_downlink_cost`) −$184,920, test stands −$5,750, small charges −$560, compute revenue +$203,390. Residual $1.5. Nothing was sold.
2. Between ticks 1503 and 2231 every off-Earth asset was destroyed. The 7 spent upper stages had no onboard program, overheated past 395 K and were shattered (`fleet_value` $267K to $0). The 6 compute buses lost health steadily, then wrecked at ticks 1582 to 1610 and were shattered by tick 1730 (`infrastructure_value` $939K to $0). Cash stayed flat because $93K of compute revenue offset $72K of data fees.
3. Holdings: cash at 1.00x; booster `bst-37867` at 49.6% of its $82,146 cost basis; about 48 t of salvage at `leo_return` at about $560/t; home pad $0; no assemblies, kits, escrow, debt or orders. The server's breakdown sums to its NEV exactly in every row.
4. One leak is live: data fees restarted at tick 2361, about $5/tick ($7 in bursts), $37K to $54K by match end. They are overage charges on compact telemetry pulls, 10 to 12 per 8 ticks against a free quota of 6. No process on the VM makes them; the caller is not identified.

The teammates' dump says the data fees stopped with the $0 peering policy at tick 1864. They did not: they ran to tick 1957, stopped when the server reset its stream and tariff, and have restarted.

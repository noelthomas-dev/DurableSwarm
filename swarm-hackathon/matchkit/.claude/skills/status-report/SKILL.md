---
name: status-report
description: Produce the 5-minute status line for the humans (time left, NEV and rank, cash/debt, revenue per tick and buses, controller state, warnings, tripwires) from one check.sh run plus the agent-ops ledger. Use every 5 minutes and whenever someone asks "where are we".
---

# status-report

```bash
bin/dr playbook/check.sh
bin/dr "curl -s localhost:8410/v1/status | jq -c '[.missions[] | {id: (.id // .mission_id), state}]'"
bin/dr "curl -s localhost:8300/api/ledger | jq -c '.budget | {spent_total, total_cap, lines: [.lines[] | {line, spent, cap, soft, hard}]}'"   # agent-ops spend (R7)
```

Write at most 6 lines:

```
T+<mm> (tick <t>, <mm> min left) · NEV $<x.x>M rank <r>/<n> (leader $<y.y>M) · <k> teams in orbit
cash $<a>k · debt $<b>k · rev $<c>/tick from <buses> bus(es) ($<c/buses>/bus)
controller: <missions and states>; last: <newest mission/hold/policy line>
next: <next bus ETA or "relaunch skipped: …"> · RFPs: <open bids / wins / deliveries>
fuel ask lox $<p>/t (T+4: $<p0>) · ingestor lag <n>
⚠ <tripwire R# and the action being taken>   ← only if one fired
```

Rules: numbers from this run only (the leaderboard line is mission-control's last poll and can lag whoami by a few ticks; quote whoami's NEV as ours); mark anything older with its tick. If a value is `null`, say "not reported" (U9) rather than 0. If `seq_lag` > 5 (early warning) or the controller is unreachable (R8 at 10 ticks), that is the first line.

Tripwire scan while you have the numbers (docs/03 §2): R1 (rev 0 with a bus), R2 (scrub > 30 ticks), R3 (FAILED), R4 (won RFP deadline < 40 ticks, not launched), R5 (fuel ask +20% since T+4), R6 (debt with no launch for 5 min and no idle repay line), R7 (ledger), R8 (service down), R12 (rank −5 in 15 min or a rival +$5M in 10 min).

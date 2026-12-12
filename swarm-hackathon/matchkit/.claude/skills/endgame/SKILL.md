---
name: endgame
description: The last 15 minutes of the match and the hand-off to judging - stop launches that cannot pay back, make sure debt is repaid, keep every asset healthy, cancel stale orders, back up, and keep the stack running for the 15:00 floor walk and 16:30 finals. Use at end minus 15 minutes.
---

# endgame

NEV at the final tick is what counts. Debt subtracts 1:1; a wreck keeps 5%; anything mid-flight or mid-transit may not count.

## end − 15 min

```bash
bin/dr playbook/check.sh
bin/dr "curl -s localhost:8410/v1/status | jq -c '[.missions[] | {id: (.id // .mission_id), state}]'"
```

1. **Launches.** The controller starts no new launch in the last 6 minutes (`stop_before_end_ticks = 360`). A launch starting now must earn back fuel + the lifter's non-appraised share in the minutes left; if the payback rule already prints `relaunch skipped`, it will not start one. If a mission is mid-way (FUELED/SOFTWARE_READY) and weather is holding it, tell the Captain: an asset on the pad is still counted; do not override weather to fly it.
2. **RFPs.** The bidder stops new bids ~8 minutes before the end. A won RFP that cannot be delivered in time: the bond is lost either way; do not launch a risky flight for it.
3. **Debt.** The controller repays all credit from cash in the last 6 minutes, and idle repay should already have cut it. Check `credit_debt` in check.sh. If cash < debt, repay what we can (it does). If the controller is down at this point: `bin/dr playbook/plan.sh repay-final-$(date +%H%M) '[{"kind":"repay_credit","amount":<debt>}]' captain` (Captain's yes).
4. **Health.** Every bus line in check.sh: temp < 335 K, health > 0.9. A bus heading for runaway (> 395 K) loses 28% health per tick: tell the Captain at once.
5. **Orders.** We place no resting orders by default. If someone did, cancel stale ones only (escrow counts in NEV; cancelling gains nothing unless the order could fill badly).
6. **No new code, no restarts** unless a service is down (R8).

## end − 2 min

`bin/dr playbook/check.sh` once more. Post: NEV, rank, debt, buses earning.

## After the final tick

```bash
bin/dr scripts/match_backup.sh
bin/dr playbook/check.sh
```

Post the final line (NEV, rank, flights flown/failed, RFPs won/delivered, revenue total). Then keep everything running for judging: mission-control (fleet, flights, leaderboard), controller timeline and mission history, agent-ops board and ledger. Do not stop agent-ops until after 16:30 unless the budget line is hit (R7); then stop only agent-ops. The demo checklist is in docs/09 ("After the match").

---
name: market-pivot
description: Every 20-30 minutes, or when the leaderboard or prices move sharply (R5, R12), measure how crowded compute is, whether another bus still pays back, what rivals are doing, and whether a second market beats compute - then bring the Captain one recommendation. Uses best-response reasoning against a competent field.
---

# market-pivot

## 1. Measure (all free)

```bash
bin/dr python3 playbook/crowding.py          # compute price fraction, world Q (60-tick avg), bus-equivalents in the field,
                                             # our $/tick per bus, what a bus deployed now earns by the end, 10/30-min trends
bin/dr playbook/check.sh                     # cash, debt, rank, top 5, controller lines
bin/dr "curl -s localhost:8200/api/leaderboard | jq -r '.latest[:12][] | \"\(.rank) \(.name) nev=\(.nev|floor) asm=\(.assemblies) orbit=\(.reached_orbit) offearth=\(.off_earth_assets)\"'"
bin/dr "curl -s localhost:8410/v1/timeline | jq -r '.timeline[] | select(.kind==\"hold\" and (.msg|test(\"relaunch skipped\"))) | .msg' | tail -2"
```

crowding.py appends a snapshot to `.local/crowding.jsonl` each run, so its trend lines need at least two runs ≥ 2 minutes apart; run it every 10 minutes from T+10. TESTED on a practice world (1 bus: "~1.0 bus-equivalents in the field (ours 1)").

## 2. Read the three numbers

1. **Price fraction** f and **bus-equivalents in the field** (world Q ÷ what one of our buses actually sells; MOCK: ~1.3 PFLOP-tick per bus after pass gating, not the nominal 4.5).
2. **Per-bus revenue** and "a bus deployed now earns ~$X by the end". Compare X with the next bus's launch cost: fuel (~$0.26M MOCK) + 40% of the lifter (~$0.64M MOCK); the controller wants X > 1.1 × that.
3. **Trend**: bus-equivalents added per 10 min and the projected end price. A bus bought now earns roughly the average of today's f and the projected end f.

## 3. Best response (write this out, three lines)

- "If 40 competent teams see this price, they …" (keep building → f falls further; or they move to power/zero-g → compute steadies).
- "Our marginal bus earns ~$X over the rest of the match vs a launch cost of ~$Y." (Also count U8: if a deployed bus is appraised at 1.10 × cost, NEV gains even when cash payback fails.)
- "The alternative that is uncrowded AND within our tested capability is …" (RFP deliveries we can fly; a second pad if weather/pass gaps cost > 20%; licenses to teams still on the ground after T+120).

New markets (beamed power at SSO/GEO, zero-g reentry, mining) need new modules, site programs and, for GEO, an orbital transfer with `tof_hours` that we have not built or tested. Propose one only with: expected $/tick at the projected price, build time, what code must be written and tested, and the risk of a failed flight. The Captain decides; it is a Claude Code task, not a config change.

## 4. Recommend

One message: the three numbers, the trend, the recommendation (keep / raise cap / stop buses / RFPs up / second pad / new market), and the default if no answer in 2 minutes (reversible changes only; a new market is never a default).

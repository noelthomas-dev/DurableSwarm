---
name: triage
description: Read and explain the catalog triage (match clock, home pad geometry, fuel bill, module prices, bus designs, verdict), measure the unknowns U1–U11, or re-run triage read-only mid-match. Use at T+2 and whenever someone asks what the real catalog says.
---

# triage

`playbook/catalog_triage.py` reads only free endpoints (health, event, catalog, schema, macro, whoami) and prints seven sections. t0 already ran it into `.local/triage.txt` on the droplet.

## Read the first run

```bash
bin/dr 'cat .local/triage.txt'
```

| Section | What to pull out |
|---|---|
| 0 SCHEMA CHECK | any `MISMATCH` (must be none); the type of `modules` items (names vs objects) |
| 1 CLOCK | ticks left, end time in wall clock |
| 2 HOME | pad, latitude, corridor, chosen shell and azimuth, plane-change dv (want 0) |
| 3 FUEL | fuel bill for one launch at today's ask |
| 4 MODULES | compute_cluster, solar_array, radiator, frame_orbital: mass, cost, power (U1) |
| 5 BUS DESIGNS | the chosen flight-1 bus (mass with 5% margin ≤ cargo limit), its cost, revenue/tick estimate, payback minutes; the relaunch bus for Lifter-20 and its affordability ETA |
| 6 VERDICT | the `>>>` line |

Post to the humans, one line each: verdict and why; bus = modules, $cost, t mass, est. $/tick, payback min; fuel $/launch; anything WARN.

## Re-run mid-match (read-only; never writes the live config)

```bash
bin/dr 'd=$(date +%H%M); python3 playbook/catalog_triage.py --url "$SPACERACE_API_URL" --token "$SPACERACE_API_TOKEN" --out .local/triage-$d > .local/triage-$d.txt 2>&1; tail -60 .local/triage-$d.txt'
```

Mid-match its section 6 prints `!!! MID-MATCH RE-RUN` and the flight-1 verdict is NOT a recommendation (rehearsal: it said "NO-GO: branch C" with two buses earning). Use its compute price and implied world supply for skill `market-pivot`. Only when the Captain approves a change of bus design or branch: merge the new `payload.toml` (R10 in docs/03) — the controller resumes its missions on the new config.

## Measure the unknowns (docs/04)

```bash
# U2 Lifter-20 price
bin/dr "curl -s localhost:8410/v1/timeline | jq -r '.timeline[] | select(.msg|test(\"relaunch lifter\")) | .msg'"
# U4 revenue vs estimate: rev_per_tick / buses vs triage section 5;  U5 fuel ask drift at T+4, T+6, T+10
bin/dr playbook/check.sh
# U8 NEV appraisal: NEV just before and right after a bus deploys, minus the cash it cost (MOCK: physical_off_earth_assets_value stays 0.0; rehearsal estimate: each bus added ~$0.3M more NEV than it cost)
bin/dr 'curl -s -H "Authorization: Bearer $SPACERACE_API_TOKEN" $SPACERACE_API_URL/v1/company/whoami | jq "{tick, cash_usd, net_economic_value, physical_off_earth_assets_value}"'
# U11 rival speed: teams in orbit at T+5, T+10, T+20
bin/dr "curl -s localhost:8200/api/leaderboard | jq '[.latest[] | select(.reached_orbit==1)] | length'"
```

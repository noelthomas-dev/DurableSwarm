---
name: crash-diagnosis
description: Diagnose a FAILED flight, a stand failure, or a deployed bus that earns nothing (R1, R3) - read the playback and receipts, reproduce in the local RK4 twin, fix, re-sweep, deploy, and clear the hold. Use the moment the timeline shows FAILED, a stand miss, or rev_per_tick stuck at 0.
---

# crash-diagnosis

Replace every `<…>` placeholder in a command before running it.

The controller pauses relaunches and RFP bids after a FAILED flight until a human clears it. Speed matters, but a second failure costs more than a few minutes.

## 1. What failed

```bash
bin/dr "curl -s localhost:8410/v1/timeline | jq -r '.timeline[-40:][] | \"\(.tick) \(.kind) \(.msg)\"'"
# the mission: where, what, and the server's flight verdict (playback summary)
bin/dr "curl -s localhost:8410/v1/missions/<mission-id> | jq '{state, d: (.data | {destination, azimuth_deg, blueprint_id, payload_modules, swept_max_shear, launch_tick, playback}), last: .history[-6:]}'"
# newest flights as mission-control stored them (outcome, diagnostic, peak Q, orbit, booster)
bin/dr "curl -s localhost:8200/api/flights | jq '.flights[0:3][] | {tick, phase, outcome, diagnostic, peak_q_pa, peak_g_load, peri_km: (.achieved_periapsis_m/1000), apo_km: (.achieved_apoapsis_m/1000), booster_recovered, booster_touchdown_ms, booster_pad_error_m, propellant_remaining_t}'"
# if the stream missed the playback: only the last ~16 ticks are kept (MOCK clamps since_tick), so use it right away
bin/dr 'curl -s -H "Authorization: Bearer $SPACERACE_API_TOKEN" "$SPACERACE_API_URL/v1/company/events?since_tick=0" | jq "{since_tick, flight_playbacks: .flight_playbacks[-3:], action_results: .action_results[-10:]}"'
```

Classify: **pre-flight** (the mission went PLANNED → FAILED before buying anything: the local sweep or the HITL stand said no; there is no flight playback — the evidence is `history[-1].evidence` of the mission: `reason`, sweep `pass_rate`/`failures`, or the stand's `outcome`/`diagnostic`; diff the flight program against git (`cd ~/swarm-hackathon/team-sample && git diff flight_sw/`) and re-run the sweep at the mission's pad/azimuth/payload), **ascent** (RUD at max-Q, no orbit, bad SECO: periapsis < 145 km or e ≥ 0.22), **booster** (landing miss: touchdown > 3.5 m/s, out of fuel, Q > 72 kPa), **stand** (HITL ran and missed orbit: the payload mass or pad differs from what the sweep covered), **action** (a receipt error: field, cash, cargo limit), **bus** (deployed, no revenue: R1).

## 2. Reproduce in the twin

```bash
cd ~/swarm-hackathon/team-sample
uv run python -m sim.ascent_sweep --seeds 50 --payload <t> --shear 0 12 25 30 --lat <pad lat> --az <azimuth> --elev <m> --require-booster --json /tmp/fail.json
```

Use the exact pad, azimuth, payload mass and blueprint from the mission data. If the twin passes but the server failed, compare the playback's max-Q, throttle and pitch trace against the twin's; the difference is usually wind/shear beyond the sweep or a blueprint difference (Lifter-20 vs starter).

## 3. Fix and prove

- Flight code: edit `flight_sw/ascent_v1.py` or `booster_asds_v1.py`, lint (`python3 tools/lint_vm.py <file>`), re-run the sweep above at every payload we fly (0, 13.5, 15, 20 t) and at the home pad. All must pass.
- Controller logic: fix, `uv run pytest -q`.
- Deploy: skill `controller-ops` → "Deploy a code fix". The qualify step re-sweeps and re-runs the stand for the new script version automatically.

## 4. Clear (Captain's yes)

```bash
bin/dr 'curl -s -X POST -H "Authorization: Bearer $CONTROLLER_HTTP_TOKEN" localhost:8410/v1/clear/<mission-id>'
```

If flight 1 failed: we have no orbit, so the credit ceiling is still $1M and the bus kit (if it flew) is lost. Clearing it makes the controller start `first-orbit-r1` on its own: the same rocket, kit and fuel if it never left the pad, a new starter (and kit) if it did. If cash is now short for a second kit, set `[payload] first_flight = false` (remerge) before clearing so the retry flies empty and gets the orbit (and the $2.5M credit) first. Watch the timeline for `first-orbit-r1: retrying first orbit …`.

## R1: bus deployed, no revenue

```bash
bin/dr playbook/check.sh      # the "bus …" line: link, temp, health, fault
```

- `link` ≠ `high_gain_pass`: pass gap; wait up to 60 ticks.
- `temp` outside 218–335 K: thermal. Hot → next bus gets one more radiator (`[payload] relaunch_modules`, skill `controller-ops`). > 395 K is runaway (−28% health per tick): tell the Captain at once; `set_policy` with a lower `duty_cycle` via a plan is the only immediate lever.
- `fault=1` or health < 0.9: read the site program's outputs in telemetry (`/api/fleet`), check that `site_fdir_v1` is bound (timeline `bind_site_autonomy`).
- MOCK reports `power=0.0` on an earning bus: do not trust power alone.

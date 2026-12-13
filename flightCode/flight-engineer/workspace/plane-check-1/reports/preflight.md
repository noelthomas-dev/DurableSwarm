# Preflight plane-check-1: NO-GO

Generated 2026-12-13T00:52:43Z. Simulation only; nothing was sent to the game.

## Failing items

- **money**: $523,482 of credit would be drawn (allow_credit is on) but payback before match end is not shown
- **plane-change propellant**: worst calibrated run leaves 1.23 t at SECO, needs 2.01 t (server quote 1.61 t + 25%); twin is 4.44 t optimistic, worst real shortfall -5.46 t; heaviest payload that passes: 12.6 t

## Warnings

- target inclination is below the pad latitude: azimuth 90 assumed, plane change 1.9 deg = about 254 m/s from the upper-stage margin
- payback 2994 ticks exceeds the 1687 ticks left (NEV still counts the placed asset at 1.10x; not part of the verdict rule)

## Could not be resolved (not guessed)

- nothing

## What would fly

- target `leo_freeflyer`, azimuth 90.0 deg (inclination 28.5)
- payload `compute-bus`: 13.35 t (config launch.payload_t 13.35), modules [('frame_orbital', 1), ('compute_cluster', 2), ('solar_array', 3), ('radiator', 3)]
- programs: {'ascent': 'flight_sw/ascent_v2.py', 'booster': 'flight_sw/booster_asds_v1.py', 'site': 'site_sw/site_fdir_v4.py'}; substituted: none
- duty 1.0, cash floor $5,000, relaunch {'enabled': True, 'max_missions': 16, 'min_cash_usd': 0.0, 'mode': 'interval'}

## Evidence

- lint ascent `flight_sw/ascent_v2.py` sha 370bead91d86b8e3 mtime 2026-12-12T22:14:16Z: ok; telemetry keys missing live: none
- lint booster `flight_sw/booster_asds_v1.py` sha 6837e0d060afeb02 mtime 2026-12-12T21:35:54Z: ok; telemetry keys missing live: none
- lint site `site_sw/site_fdir_v4.py` sha 0464e0df3e8c6b2b mtime 2026-12-12T20:18:36Z: ok; telemetry keys missing live: none
- ascent: 20/20 orbit, margin {'min': 9.538, 'median': 11.209}
- booster: {'seeds': 10, 'booster_landed': 10, 'booster_rate': 1.0, 'failures': []}
- plane change: FAIL: calibrated worst 1.23 t at SECO (nominal 6.69 t) against 2.01 t required; twin bias 4.44 t; 180 runs at shear 0/15/30; heaviest passing payload 12.6 t
- 'margin' is: the twin's upper-stage propellant at SECO (stage 2 fuel when orbit is reached). It IS that quantity, but the twin runs about twin_bias_t optimistic against the server's flights table, and the earlier check used 20 seeds at zero wind shear with no plane-change subtraction.
  - relaunch-10 leo_return 12.3 t: twin 11.08 t, real 6.72 t (success)
  - relaunch-11 leo_return 12.3 t: twin 11.08 t, real 8.38 t (success)
  - relaunch-12 leo_return 13.45 t: twin 10.06 t, real 6.47 t (success)
  - relaunch-13 leo_freeflyer 13.45 t: twin 11.21 t, real 6.67 t (success)
  - relaunch-14 leo_freeflyer 12.35 t: twin 12.23 t, real 7.57 t (success)
  - relaunch-15 leo_freeflyer 13.35 t: twin 11.21 t, real 6.7 t (success)
  - relaunch-16 leo_freeflyer 13.35 t: twin 11.21 t, real 1.31 t (fuel_exhausted)
- site lunar_night: PASS (min health 0.995, max bus 302.9 K, 0 ticks > 335 K)
- site cme_storm: PASS (min health 0.995, max bus 302.9 K, 0 ticks > 335 K)
- site cryo_boiloff: PASS (min health 0.899, max bus 308.4 K, 0 ticks > 335 K)
- site silica_glaze: PASS (min health 0.995, max bus 302.9 K, 0 ticks > 335 K)
- site high_heat: PASS (min health 0.995, max bus 358.8 K, 72 ticks > 335 K)
- site kessler_debris: PASS (min health 0.995, max bus 302.9 K, 0 ticks > 335 K)
- site orbital_conjunction: PASS (min health 0.995, max bus 302.9 K, 0 ticks > 335 K)
- site coolant_leak: PASS (min health 0.995, max bus 312.7 K, 0 ticks > 335 K)
- site contract: ok

## Money (estimates labelled)

```json
{
 "tick": 8393,
 "cash_usd": 5518.04,
 "nev": -1446479.958040263,
 "credit_debt": 2251051.9976663142,
 "estimates": {
  "kit_usd": 243000,
  "kit_basis": "0.9 x catalog import cost x 1.08 insured (controller payload_cost)",
  "fuel_usd": 148000.0,
  "lifter_rebuild_usd": 133000.0,
  "note": "ESTIMATES, not quotes: fuel and lifter figures are the team's round numbers"
 },
 "cash_floor_usd": 5000.0,
 "cash_floor_basis": "payload.cash_reserve_usd (what the controller adds to `need`)",
 "relaunch": {
  "enabled": true,
  "max_missions": 16,
  "min_cash_usd": 0.0,
  "mode": "interval"
 },
 "launch_cost_usd": 524000,
 "cash_after_launch_usd": -518482,
 "above_floor": false,
 "allow_credit": true,
 "credit_shortfall_usd": 523482,
 "sells": "orbital_compute",
 "market": {
  "price": 53.042222277904656,
  "saturation": 16.444309787533403,
  "base_price": 620.0,
  "tick": 8393,
  "source": "macro_snapshots"
 },
 "compute_clusters": 2,
 "revenue_basis": "MEASURED on our flights relaunch-11 (two clusters, about 3.3 x price, ticks 6071 to 6098) and relaunch-12 (one cluster, about 1.75 to 1.98 x price, ticks 6410 to 6484): revenue per tick = 1.75 x clusters x clearing price, capped at 3.3 x price = 3.3 x price for 2 cluster(s), price held flat",
 "revenue_per_tick_usd": 175.0,
 "payback_ticks": 2994,
 "payback_rule": "revenue x (ticks left - 60) >= 1.1 x (fuel + lifter cost)",
 "pays_back_before_end": false,
 "ticks_left": 1687
}
```

## Check by hand (the workflow cannot see these)

- fleet gate / health gate state inside the team-controller (not visible from here)
- weather hold: home pad clearance and wind shear at launch time (allowed_clearance in the config)
- the paid stand: no site program result here is a stand result; the twin is a surrogate
- live collision risk and debris at the target node at arrival
- credit line / debt and any spend already queued in the controller

## Paid stand request (NOT sent)

```json
{
 "note": "NOT SENT. A teammate may approve these paid requests; flight-engineer never sends them.",
 "site": {
  "method": "POST",
  "path": "/v1/company/test-stand/autonomy",
  "cost_usd": 750,
  "body": {
   "code": "<contents of team-sample/site_sw/site_fdir_v4.py>",
   "scenario": "high_heat",
   "ticks": 72
  },
  "body_note": "field names per live SKILL.md 'Qualification Stand Request Bodies' (code; scenario and ticks: confirm against that section before sending)"
 },
 "flight": {
  "method": "POST",
  "path": "/v1/company/test-stand/flight",
  "cost_usd": 2000,
  "body": {
   "blueprint_id": "bp_starter_lifter_mk1",
   "phase": "ascent",
   "spaceport_id": "earth_tanegashima",
   "launch_azimuth_deg": 90.0,
   "payload_mass_t": 13.35,
   "script": "<contents of flight_sw/ascent_v2.py>",
   "booster_script": "<contents of flight_sw/booster_asds_v1.py>"
  }
 }
}
```

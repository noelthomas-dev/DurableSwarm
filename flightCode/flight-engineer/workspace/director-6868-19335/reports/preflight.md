# Preflight director-6868-19335: GO

Generated 2026-12-12T23:48:57Z. Simulation only; nothing was sent to the game.

## Failing items

- none

## Warnings

- credit: $461,993 would be drawn (allow_credit is on; the controller checks the credit headroom before it marks a launch ready)
- target inclination is below the pad latitude: azimuth 90 assumed, plane change 1.9 deg = about 254 m/s from the upper-stage margin

## Could not be resolved (not guessed)

- nothing

## What would fly

- target `leo_freeflyer`, azimuth 90.0 deg (inclination 28.5)
- payload `repair-bus`: 13.45 t (config launch.payload_t 13.45), modules [('frame_orbital', 1), ('compute_cluster', 1), ('solar_array', 3), ('radiator', 2), ('fabricator', 1)]
- programs: {'ascent': 'flight_sw/ascent_v2.py', 'booster': 'flight_sw/booster_asds_v1.py', 'site': 'site_sw/site_fdir_v4.py'}; substituted: none
- duty 1.0, cash floor $50,000, relaunch {'enabled': True, 'max_missions': 14, 'min_cash_usd': 0.0, 'mode': 'interval'}

## Evidence

- lint ascent `flight_sw/ascent_v2.py` sha 370bead91d86b8e3 mtime 2026-12-12T22:14:16Z: ok; telemetry keys missing live: none
- lint booster `flight_sw/booster_asds_v1.py` sha 6837e0d060afeb02 mtime 2026-12-12T21:35:54Z: ok; telemetry keys missing live: none
- lint site `site_sw/site_fdir_v4.py` sha 0464e0df3e8c6b2b mtime 2026-12-12T20:18:36Z: ok; telemetry keys missing live: none
- ascent: 20/20 orbit, margin {'min': 9.409, 'median': 11.188}
- booster: {'seeds': 10, 'booster_landed': 10, 'booster_rate': 1.0, 'failures': []}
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
 "tick": 6862,
 "cash_usd": 68266.53,
 "nev": -154268.309615548,
 "credit_debt": 520498.1214243962,
 "estimates": {
  "kit_usd": 199260,
  "kit_basis": "0.9 x catalog import cost x 1.08 insured (controller payload_cost)",
  "fuel_usd": 148000.0,
  "lifter_rebuild_usd": 133000.0,
  "note": "ESTIMATES, not quotes: fuel and lifter figures are the team's round numbers"
 },
 "cash_floor_usd": 50000.0,
 "cash_floor_basis": "payload.cash_reserve_usd (what the controller adds to `need`)",
 "relaunch": {
  "enabled": true,
  "max_missions": 14,
  "min_cash_usd": 0.0,
  "mode": "interval"
 },
 "launch_cost_usd": 480260,
 "cash_after_launch_usd": -411993,
 "above_floor": false,
 "allow_credit": true,
 "credit_shortfall_usd": 461993,
 "support_modules": "fabricator: for repair in orbit, not priced as revenue",
 "sells": "orbital_compute",
 "market": {
  "price": 107.52953113797027,
  "saturation": 7.332089125637253,
  "base_price": 620.0,
  "tick": 6868,
  "source": "macro_snapshots"
 },
 "compute_clusters": 1,
 "revenue_basis": "MEASURED on our flights relaunch-11 (two clusters, about 3.3 x price, ticks 6071 to 6098) and relaunch-12 (one cluster, about 1.75 to 1.98 x price, ticks 6410 to 6484): revenue per tick = 1.75 x clusters x clearing price, capped at 3.3 x price = 1.75 x price for 1 cluster(s), price held flat",
 "revenue_per_tick_usd": 188.2,
 "payback_ticks": 2552,
 "payback_rule": "revenue x (ticks left - 60) >= 1.1 x (fuel + lifter cost)",
 "pays_back_before_end": true,
 "ticks_left": 3218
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
   "payload_mass_t": 13.45,
   "script": "<contents of flight_sw/ascent_v2.py>",
   "booster_script": "<contents of flight_sw/booster_asds_v1.py>"
  }
 }
}
```

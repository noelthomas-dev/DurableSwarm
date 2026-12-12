# Preflight preflight-live-3: NO-GO

Generated 2026-12-12T21:51:53Z. Simulation only; nothing was sent to the game.

## Failing items

- **site contract check**: ['creep: duty climbs to 1.0 after 60 calm ticks on one loop']

## Warnings

- target inclination is below the pad latitude: azimuth 90 assumed, plane change 1.9 deg = about 254 m/s from the upper-stage margin

## Could not be resolved (not guessed)

- nothing

## What would fly

- target `leo_freeflyer`, azimuth 90.0 deg (inclination 28.5)
- payload `beam-bus`: 12.6 t (config launch.payload_t 12.6), modules [('frame_orbital', 1), ('solar_power_transmitter', 2), ('radiator', 2)]
- programs: {'ascent': 'flight_sw/ascent_v1.py', 'booster': 'flight_sw/booster_asds_v1.py', 'site': 'site_sw/site_beam_v1.py'}; substituted: none
- duty 1.0, cash floor $260,000, relaunch {'enabled': False, 'max_missions': 7, 'min_cash_usd': 2500000.0, 'mode': 'afford'}

## Evidence

- lint ascent `flight_sw/ascent_v1.py` sha bc2b19105f7b073e mtime 2026-12-12T21:35:54Z: ok
- lint booster `flight_sw/booster_asds_v1.py` sha 6837e0d060afeb02 mtime 2026-12-12T21:35:54Z: ok
- lint site `site_sw/site_beam_v1.py` sha f52c0e64771f8e12 mtime 2026-12-12T21:35:42Z: ok
- ascent: 20/20 orbit, margin {'min': 10.051, 'median': 11.883}
- booster: {'seeds': 10, 'booster_landed': 10, 'booster_rate': 1.0, 'failures': []}
- site lunar_night: PASS (min health 0.995, max bus 307.8 K, 0 ticks > 335 K)
- site cme_storm: PASS (min health 0.995, max bus 308.2 K, 0 ticks > 335 K)
- site cryo_boiloff: PASS (min health 0.899, max bus 310.0 K, 0 ticks > 335 K)
- site silica_glaze: PASS (min health 0.995, max bus 307.8 K, 0 ticks > 335 K)
- site high_heat: PASS (min health 0.995, max bus 358.8 K, 72 ticks > 335 K)
- site kessler_debris: PASS (min health 0.995, max bus 308.6 K, 0 ticks > 335 K)
- site orbital_conjunction: PASS (min health 0.995, max bus 307.8 K, 0 ticks > 335 K)
- site coolant_leak: PASS (min health 0.995, max bus 312.8 K, 0 ticks > 335 K)
- site contract: ['creep: duty climbs to 1.0 after 60 calm ticks on one loop']

## Money (estimates labelled)

```json
{
 "tick": 4078,
 "cash_usd": 1117982.98,
 "nev": 1185654.3588683587,
 "credit_debt": 0.0,
 "estimates": {
  "kit_usd": 182736,
  "kit_basis": "0.9 x catalog import cost x 1.08 insured (controller payload_cost)",
  "fuel_usd": 148000.0,
  "lifter_rebuild_usd": 133000.0,
  "note": "ESTIMATES, not quotes: fuel and lifter figures are the team's round numbers"
 },
 "cash_floor_usd": 260000.0,
 "cash_floor_basis": "payload.cash_reserve_usd (what the controller adds to `need`)",
 "relaunch": {
  "enabled": false,
  "max_missions": 7,
  "min_cash_usd": 2500000.0,
  "mode": "afford"
 },
 "launch_cost_usd": 463736,
 "cash_after_launch_usd": 654247,
 "above_floor": true,
 "sells": "beamed_energy",
 "market": {
  "price": 223.57537916665214,
  "saturation": 1.764502952593142,
  "base_price": 480.0,
  "tick": 4081,
  "source": "macro_snapshots"
 },
 "revenue_basis": "ESTIMATE: 840.0 kW generated x 8.64 h x 0.66 sunlit x duty, no beam or conversion loss, price held flat",
 "revenue_per_tick_usd": 1070.9,
 "payback_ticks": 433,
 "ticks_left": 6002,
 "pays_back_before_end": true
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
   "code": "<contents of team-sample/site_sw/site_beam_v1.py>",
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
   "payload_mass_t": 12.6,
   "script": "<contents of team-sample/flight_sw/ascent_v1.py>",
   "booster_script": "<contents of team-sample/flight_sw/booster_asds_v1.py>"
  }
 }
}
```

# Preflight lunar-flight-check: NO-GO

Generated 2026-12-13T01:28:13Z. Simulation only; nothing was sent to the game.

## Failing items

- **site program**: not run: no site program resolved, or lint failed
- **money**: $154,019 of credit would be drawn (allow_credit is on) but payback before match end is not shown

## Warnings

- none

## Could not be resolved (not guessed)

- no site program configured (payload disabled or site_script empty)
- what the payload sells (no transmitter or compute module): payback not computed

## What would fly

- target `leo_return`, azimuth 46.02 deg (inclination 51.64)
- payload `None`: 0.0 t (config launch.payload_t None), modules []
- programs: {'ascent': 'flight_sw/ascent_v2.py', 'booster': 'flight_sw/booster_asds_v1.py', 'site': None}; substituted: none
- duty 1.0, cash floor $0, relaunch {'enabled': True, 'max_missions': 17, 'min_cash_usd': 0.0, 'mode': 'interval'}

## Evidence

- lint ascent `flight_sw/ascent_v2.py` sha 370bead91d86b8e3 mtime 2026-12-12T22:14:16Z: ok; telemetry keys missing live: none
- lint booster `flight_sw/booster_asds_v1.py` sha 6837e0d060afeb02 mtime 2026-12-12T21:35:54Z: ok; telemetry keys missing live: none
- ascent: 20/20 orbit, margin {'min': 19.032, 'median': 21.637}
- booster: {'seeds': 10, 'booster_landed': 10, 'booster_rate': 1.0, 'failures': []}

## Money (estimates labelled)

```json
{
 "tick": 9248,
 "cash_usd": 126981.45,
 "nev": -1635755.6530380195,
 "credit_debt": 2518397.1763378116,
 "estimates": {
  "kit_usd": 0,
  "kit_basis": "0.9 x catalog import cost",
  "fuel_usd": 148000.0,
  "lifter_rebuild_usd": 133000.0,
  "note": "ESTIMATES, not quotes: fuel and lifter figures are the team's round numbers"
 },
 "cash_floor_usd": 0.0,
 "cash_floor_basis": "payload.cash_reserve_usd (what the controller adds to `need`)",
 "relaunch": {
  "enabled": true,
  "max_missions": 17,
  "min_cash_usd": 0.0,
  "mode": "interval"
 },
 "launch_cost_usd": 281000,
 "cash_after_launch_usd": -154019,
 "above_floor": false,
 "allow_credit": true,
 "credit_shortfall_usd": 154019,
 "sells": null,
 "ticks_left": 832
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
   "code": "<contents of team-sample/<site program>>",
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
   "launch_azimuth_deg": 46.02,
   "payload_mass_t": 0.0,
   "script": "<contents of flight_sw/ascent_v2.py>",
   "booster_script": "<contents of flight_sw/booster_asds_v1.py>"
  }
 }
}
```

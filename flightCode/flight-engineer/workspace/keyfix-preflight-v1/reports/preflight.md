# Preflight keyfix-preflight-v1: NO-GO

Generated 2026-12-12T22:05:34Z. Simulation only; nothing was sent to the game.

## Failing items

- **telemetry keys ascent (ascent_v1)**: reads keys the live flight computer does not supply (KeyError at T+0 on the server): body_mu_m3_s2 (line 37), body_mu_m3_s2 (line 118)
- **ascent sweep**: orbit rate 0.0 (0/20); first failures: [{'seed': 1, 'outcome': 'vm_error', 'diag': "KeyError: 'body_mu_m3_s2'", 'apo_km': 0.0, 'peri_km': -6366.8, 'peak_q_pa': 0, 'peak_g': 0.0, 'upper_fuel_left_t': 520.0, 'max_ops_step': 0}, {'seed': 2, 'outcome': 'vm_error', 'diag': "KeyError: 'body_mu_m3_s2'", 'apo_km': 0.0, 'peri_km': -6366.8, 'peak_q_pa': 0, 'peak_g': 0.0, 'upper_fuel_left_t': 520.0, 'max_ops_step': 0}]

## Warnings

- none

## Could not be resolved (not guessed)

- nothing

## What would fly

- target `leo_return`, azimuth 46.02 deg (inclination 51.64)
- payload `compute-bus`: 12.6 t (config launch.payload_t 12.2), modules [('frame_orbital', 1), ('solar_power_transmitter', 2), ('radiator', 2)]
- programs: {'ascent': 'flight_sw/ascent_v1.py', 'booster': 'flight_sw/booster_asds_v1.py', 'site': 'site_sw/site_beam_v5.py'}; substituted: none
- duty 1.0, cash floor $260,000, relaunch {'enabled': True, 'max_missions': 8, 'min_cash_usd': 2500000.0, 'mode': 'afford'}

## Evidence

- lint ascent `flight_sw/ascent_v1.py` sha bc2b19105f7b073e mtime 2026-12-12T21:35:54Z: ok; telemetry keys missing live: ['body_mu_m3_s2', 'body_mu_m3_s2']
- lint booster `flight_sw/booster_asds_v1.py` sha 6837e0d060afeb02 mtime 2026-12-12T21:35:54Z: ok; telemetry keys missing live: none
- lint site `site_sw/site_beam_v5.py` sha fe600b327ce3606b mtime 2026-12-12T21:23:36Z: ok; telemetry keys missing live: none
- ascent: 0/20 orbit, margin {'min': None, 'median': None}
- booster: {'seeds': 10, 'booster_landed': 10, 'booster_rate': 1.0, 'failures': []}
- site lunar_night: PASS (min health 0.8082, max bus 333.4 K, 0 ticks > 335 K)
- site cme_storm: PASS (min health 0.999, max bus 333.7 K, 0 ticks > 335 K)
- site cryo_boiloff: PASS (min health 0.926, max bus 335.7 K, 1 ticks > 335 K)
- site silica_glaze: PASS (min health 0.998, max bus 316.8 K, 0 ticks > 335 K)
- site high_heat: PASS (min health 0.998, max bus 376.3 K, 72 ticks > 335 K)
- site kessler_debris: PASS (min health 0.999, max bus 332.0 K, 0 ticks > 335 K)
- site orbital_conjunction: PASS (min health 0.999, max bus 332.0 K, 0 ticks > 335 K)
- site coolant_leak: PASS (min health 0.998, max bus 336.6 K, 3 ticks > 335 K)
- site contract: ok

## Money (estimates labelled)

```json
{
 "tick": 4403,
 "cash_usd": 864134.3,
 "nev": 891061.2041780725,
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
  "enabled": true,
  "max_missions": 8,
  "min_cash_usd": 2500000.0,
  "mode": "afford"
 },
 "launch_cost_usd": 463736,
 "cash_after_launch_usd": 400398,
 "above_floor": true,
 "sells": "beamed_energy",
 "market": {
  "price": 154.51857391601413,
  "saturation": 3.2406502520919798,
  "base_price": 480.0,
  "tick": 4411,
  "source": "macro_snapshots"
 },
 "revenue_basis": "ESTIMATE: 840.0 kW generated x 8.64 h x 0.66 sunlit x duty, no beam or conversion loss, price held flat",
 "revenue_per_tick_usd": 740.1,
 "payback_ticks": 627,
 "ticks_left": 5677,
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
   "code": "<contents of team-sample/site_sw/site_beam_v5.py>",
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
   "payload_mass_t": 12.6,
   "script": "<contents of flight_sw/ascent_v1.py>",
   "booster_script": "<contents of flight_sw/booster_asds_v1.py>"
  }
 }
}
```

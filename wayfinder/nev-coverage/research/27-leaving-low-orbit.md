# 27: Can a craft of ours leave low orbit, and how far can it get?

**Yes, but only nearly empty.** A Starter upper stage that carries no kit has about 4.1 km/s left in low orbit, which is enough for `meo_ring`, `lunar_gateway` or `eml2_halo` with little or no margin and not enough for `geo_ring`. With 4 t or more of payload it reaches nothing beyond low orbit on one launch. Nobody on the team has flown an in-space leg, so the server's own Δv figure for any leg is still unknown.

Read-only study, about 00:10 to 00:20 UTC Dec 13 2026 (tick about 7440). Nothing sent to the game. "Manual" is `/tmp/main-scratch/SKILL.live.md`; "schema" is `/tmp/research-04/v1_schema` on the VM. **Inference** marks anything not observed.

## Δv left in low orbit, Starter upper stage

| Payload carried onward (t) | Propellant left (t) | Δv left (m/s) | Reaches (see leg table) |
|---:|---:|---:|---|
| 0 | 16.9 | 4,130 | MEO, gateway, EML-2: marginal. LLO: no margin. GEO: no |
| 2 | 15.3 | 3,470 | EML-2 on a low-energy path only (**inference**) |
| 4 | 13.8 | 2,910 | nothing |
| 6 | 12.3 | 2,430 | nothing |
| 8 | 10.7 | 2,000 | nothing |
| 10 | 9.2 | 1,630 | nothing |
| 13.45 | 6.5 | 1,060 | nothing (2,060 m/s if the kit is deployed first and the stage leaves empty) |

How the table was built:
- Stage data from the catalog blueprint: dry 9.9887 t, bus 1.4 t, 110 t hydrolox, Isp 463.79 s (exhaust velocity 4,548 m/s).
- Real flights (controller `pending`, `launch_transit` receipts): `relaunch-10` 12.3 t payload, 6.7 t left; `relaunch-11` 12.3 t, 8.4 t; `relaunch-12` 13.4 t, 6.5 t; `relaunch-13` 13.4 t, 6.7 t after a 258 m/s plane change that burned 1.61 t.
- Those fit an upper-stage burn of about 6,630 m/s from staging to orbit. Holding that constant gives `left = 16.86 − 0.767 × payload`. The no-kit point agrees with flight 1 (18.2 t left) and the local twin (16.5 to 22.9 t). **Inference**: the fit is slightly pessimistic for light payloads.
- A launch to `leo_freeflyer` from our pad also pays the 258 m/s plane change (about 1 t with no kit), so subtract about 250 m/s from the first rows for that shell.
- Mission-control `assembly_vitals` gives only total `fuel_t` per stage, not tonnes by commodity; all five spent stages are scrapped or shattered now.

## Legs from `leo_freeflyer` (560 km, 28.5°)

| Destination | Δv needed (km/s) | State now (catalog, tick about 7440) |
|---|---:|---|
| `meo_ring` (20,200 km, 55°) | 3.35 coplanar, 3.95 with the 26.5° plane change at apogee | debris 2.6 t, risk 7.5% |
| `geo_ring` (0.2°) | 4.16 | **debris 336 t, risk 100%** (it was 0.5 t at tick 5773) |
| `lunar_gateway` (EML-1) | about 3.7 to 3.8 | debris 0.05 t, risk 3.4% |
| `eml2_halo` | about 3.4 (low energy) to 3.9 (direct) | clean |
| `eml4_shipyard` | about 4.0 | clean |
| `llo_depot` | about 3.95 to 4.0 | **debris 77 t, risk 100%** |
| any near-Earth asteroid (`nea_kamooalewa`, `nea_apophis`, `nea_bennu`, …) | departure alone 3.1 (escape) to 4.3 (`v_inf` 5 km/s), plus the rendezvous burn | not reachable |

- These are my own two-burn transfers from the catalog's orbital elements. **Inference**: the manual gives no leg table. Its only rules are the Oberth departure burn (line 315, `dv_oberth = sqrt(v_inf^2 + v_esc^2) - v_circ`) and Tsiolkovsky (line 317). The server's number per leg is unknown until one receipt exists.

## 1. What `launch_transit` needs from an orbital node

- Schema fields: `assembly_id` (required), `destination_node`, `tof_hours`, `transfer_mode` (`hohmann | lambert | fast_burn | low_energy`), `cargo`, `kits`, `entry_fpa_deg`, `target_body`, `target_lat_deg`, `target_lon_deg`, `launch_azimuth_deg`, `weather_override`.
- Schema note: "Executes closed-loop RK4 ascent/departure … and initiates Keplerian/Lambert transit; Earth launches stage through LEO first."
- Manual line 186: `destination_node` is required unless land-anywhere targeting is used. Line 312: surface launches "must insert into low parking orbit first".
- Propellant rule: manual line 317, `m_prop = m_0 * (1 - exp(-dv / (Isp_vac * 9.80665)))`, taken from the craft's own tanks.
- Flight software: the manual lists programs for ascent, booster landing, descent, reentry and docking only. In our mock server an orbit-to-orbit leg needs none, and a surface arrival needs a bound descent or reentry program. **Inference** that the live server matches.
- Transit time is `tof_hours`. One tick is about 8.6 hours (Earth turns 129.6° per tick, manual line 197). A low-orbit to MEO transfer is about 3 hours, so 1 tick; the gateway is 4 to 5 days, so about 12 to 14 ticks (**inference**).

## 4. Refuelling in low orbit

- Actions exist: `refuel_assembly` ("from co-located node inventory (or `from_assembly_id`)"), `transfer_propellant` (between co-located assemblies), `buy_depot_fuel` (from a rival's public depot).
- Market today: the only propellant offer off Earth is 1.217 t of `lh2` at $6,200/t at `leo_return` (mission-control `book_top`, tick 7438). Nothing at `leo_freeflyer`. One rival depot once listed `lh2` $6,200 and `lox` $1,800 at `leo_return`; it was last seen at tick 4862.
- So buying fuel in orbit adds nothing useful. Bringing our own does:
  - **Propellant as cargo.** A no-kit launch carrying 13.45 t of `lox` + `lh2` as cargo, loaded into the tanks in orbit, gives about 20 t and about 4,600 m/s with no payload (**inference**: assumes cargo lands in node inventory and `refuel_assembly` accepts it there).
  - **A tanker launch.** A second no-kit launch can pass its 16.9 t to a craft carrying 4 t: about 30.6 t on board and about 4,980 m/s, enough for the gateway, LLO or MEO with margin. Cost is one more lifter and fuel, about $250k.

## 5. A bigger vehicle

- Schema `StageSpec` limits: Stage 1 up to 650 t and 26,000 kN, Stage 2+ up to 320 t and 12,000 kN, 33 engines. A design stays Earth-buildable unless cargo exceeds 80 t, solar area 300 m², radiator area 220 m², or a stage is nuclear or electric (manual line 329).
- On file: `designs/lifter32.json` (650 t + 180 t). Research 22 twin result with a 7.8 t kit: 2.5 to 3.3 km/s left with the booster recovered, 3.0 to 4.3 km/s expended. A 320 t upper stage would add more; nothing is tuned for it.
- What it would need: new constants in a copy of `ascent_v2.py` (staging reserve, pitch kick, impact limit), a matching booster program, at least one $2,000 stand run per version, and the controller's custom-lifter path fixed (it fuels a custom design as a Starter, research 22). The live build price of any custom design is unknown.

## 6. The smallest real test

**Step A, $0 (ask the server for its number).** We have one assembly at `leo_freeflyer`, the repair bus `asm-64713`, which has no engine. Sending it a transit request should be refused, and the refusal text should name the Δv or propellant the server wants (**inference** from the mock, which raises on insufficient propellant). Risk: if the server accepts, the bus leaves its node.

```json
{"plan_id": "transit-probe-<tick>", "mission_id": "relaunch-13",
 "rationale": "Ask the server what a leo_freeflyer -> meo_ring transfer needs. The bus has no engine, so a refusal is expected; the refusal text is the evidence.",
 "approval": {"required": true, "approved_by": "<name>", "approved_at_tick": <tick>},
 "steps": [{"step_name": "transit-probe", "target_tick": null, "preconditions": [],
   "actions": [{"kind": "launch_transit", "assembly_id": "asm-64713", "destination_node": "meo_ring",
                "tof_hours": 3.0, "transfer_mode": "hohmann"}],
   "confirm": {"packet": "action_receipt", "ok": false}}],
 "spend_cap_usd": 0, "abort_if": [], "expires_tick": <tick + 60>}
```

**Step B, about $254k (a real departure).** Launch a Starter with no kit to `leo_freeflyer` (lifter about $138k with the reused core, fuel about $116k), do not scrap the stage, then send the same action with the lifter's `assembly_id` and `destination_node` `meo_ring` (or `lunar_gateway` with `tof_hours` about 110). Its receipt proves the server's Δv for the leg, the propellant burned, the arrival tick, and whether an in-space leg needs a flight program. The controller cannot do this today: it scraps the stage after deploy and has no second-leg step, so it must be a hand plan with `scrap_spent_stage = false`.

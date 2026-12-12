# 19: Can we fly a zero-g manufacturing mission and sell the product?

Ticket: [19-zero-g-manufacturing-mission](../issues/19-zero-g-manufacturing-mission.md). Read at ticks 3831 to 3861 (Dec 12 2026, early afternoon PST). Nothing was sent to the game and no match-server call was made. Sources: the live catalog sample (`/tmp/insight-knowledge/real_server_samples/real_catalog.json`, tick 734, "CAT"), the live action schema (`real_schema.json`, "SCHEMA"), the live `/SKILL.md` (VM `/tmp/research-04/SKILL.md`, "SKILL" with line numbers), `/tmp/srdocs/` ("ACTIONS_REF", "PHYSICS_SPEC", `guides/sim.md`), mission-control SQL ("MC"), research 16, and a copy of the VM's `team-sample/` taken at about tick 3840 (file and line).

Labels: **[A]** assumption, **[I]** inference, **[U]** the sources do not answer. Unlabelled numbers are read from the cited source.

## Go or no-go

**Conditional go, staged: fly launch 1 (the factory and 4.45 t of feedstock, about $417K) only after two cheap checks pass; fly launch 2 (the return capsule) only after the factory shows product in inventory.**

- The margin is real on paper: a `shipyard_core` turns $16.1K of Earth feedstock into 0.45 t of `zero_g_biopharma` worth $108.8K each tick. World supply is still 0 t and the price is at base (MC macro, tick 3861).
- The smallest mission that pays for itself is **two launches, about $847K, returning 4.45 t for about $1.06M**: NEV about $1.49M against $1.19M today. Each later cycle adds about $0.31M **[I]**.
- The factory has to live about 15 ticks per batch, not thousands. That avoids the failure that killed all six of our buses.
- Four things are unknown and each can end the mission: whether `refined_rare` can be bought on Earth, what sets `microgravity_disturbed_tick`, how a return transit and its vehicle are accepted, and what `orbital_earth_return_discount: 0.18` does to the sale.
- Worst case (reentry fails after both launches): NEV about $0.43M. If launch 1 fails or the factory makes nothing: about $0.78M to $0.86M.
- Software: the controller can fly launch 1 with configuration changes and one new site program. The return leg (refuel, deorbit, reentry, sale) has no controller support and must run as human-approved plans, so it can only happen before 3:00 PM.
- No-go if either check fails, or if nobody can own the return plans before tools-down.

## 1. Mechanics

**Module.** All three recipes have `required_module: "shipyard_core"` and `vibration_sensitive: true` (CAT `recipes[5..7]`). `shipyard_core` (CAT `modules[kind=shipyard_core]`): 4.2 t, import $52,000, `power_draw_kw` 24, `heat_gen_kw` 22, `heat_reject_kw` 10, `fab_rate` 1.0, `cargo_capacity_t` 32, `storage_kwh` 40, not a frame. SKILL line 187 gives the frame: a blueprint with `frame: "frame_orbital"` and `modules: ["shipyard_core", "solar_array", "radiator"]`, built on Earth with `packed: true`, launched in `kits`, then `deploy_kit` and `bind_site_autonomy`. `frame_shipyard` is `vacuum_only` and cannot be launched from Earth (same line).

**Recipes** (CAT `recipes[]`, tonnes per recipe run):

| Recipe id | Inputs | Output | `energy_multiplier` | `heat_multiplier` | Earth base price |
|---|---|---|---:|---:|---:|
| `fabricate_zero_g_semiconductors` | 0.35 `refined_rare`, 0.9 `silicon` | 0.55 `zero_g_semiconductors` | 1.35 | 1.25 | $137,700/t |
| `zblan_optical_fiber` | 0.45 `refined_rare`, 0.7 `silicon` | 0.6 `zblan_fiber` | 1.30 | 1.20 | $175,000/t |
| `zero_g_biopharma` | 0.25 `refined_rare`, 0.2 `silicon`, 0.8 `water_ice` | 0.45 `zero_g_biopharma` | 1.40 | 1.15 | $241,800/t |

- Rate: one run per tick at `fab_rate` 1.0 and `duty_cycle` 1.0 **[I; no doc states the unit]**. A new recipe starts at 0.38 of rate and gains 0.155 per tick, capped at 1.12 (CAT `processes.physics.recipe_warmup_start`, `recipe_warmup_step`, `recipe_mastery_cap`; telemetry key `recipe_streak`, SKILL line 410).
- Value per tonne of feedstock lifted, at Tanegashima mids × 1.07 ask: biopharma $87.0K revenue for $12.9K of inputs; ZBLAN $91.3K for $25.5K; semiconductors $60.6K for $18.8K. **Biopharma is the best recipe** and the lightest load to bring home.

**Undisturbed microgravity.** SKILL line 349 is the only rule: the goods "require undisturbed orbital microgravity (`microgravity_disturbed_tick`)". **[U]** No source defines what sets that tick (docking, thrust, `evade_conjunction`, repair, other assemblies), how long it lasts, or which nodes qualify. It is not a site telemetry key (SKILL lines 409 to 410). Hints only: the node `leo_freeflyer` is named "LEO Clean Microgravity Zone (560 km)" (CAT `nodes[id=leo_freeflyer].name`) and `guides/sim.md` line 84 calls it "quiet microgravity assembly"; `guides/sim.md` line 83 lists `leo_return` for "zero-g foundries, and Earth return". Collision risk is 26% at `leo_freeflyer` and 100% at `leo_return` (CAT, tick 734; 18.8% and 85% at tick 3600 per `config/match.toml` line 9). **[I]** Fewer conjunctions mean fewer evasion burns, so `leo_freeflyer` is the safer guess. Do not dock to, repair or move the factory while it runs.

**Recipe selection.** The site program returns `"recipe": str` and `"duty_cycle": 0.0..1.5` (SKILL line 412). `set_policy` takes `recipe?`, `duty_cycle?`, `enabled?` (ACTIONS_REF line 173). Either works; a site program is mandatory on a fabrication assembly (SKILL line 388).

**Storage.** **[I]** Inputs and product sit in our node inventory at the factory's node: site telemetry exposes `inv_<commodity>`, `storage_used_t`, `storage_cap_t` (SKILL line 410), and `refuel_assembly` and `transfer_cargo` both act on "node inventory" (ACTIONS_REF lines 160, 202). `transfer_cargo` moves inventory to another company, not between our own assemblies, so no docking is needed to load a capsule: `launch_transit` takes `cargo` from the node.

**Return.** `launch_transit` with `assembly_id`, `destination_node`, `cargo`, `tof_hours` (required for orbital transfers), `transfer_mode` (`hohmann | lambert | fast_burn | low_energy`) and `entry_fpa_deg` (−89 to −0.1) (SCHEMA `actions[kind=launch_transit]`; ACTIONS_REF line 170). The vehicle needs a program bound for phase `atmospheric_reentry` (SKILL line 118; default entry state 1.03 × v_circ and −3.5°, lines 126 to 127). **[U]** No doc shows an orbit-to-Earth `launch_transit` example, says whether `destination_node` may be `earth_tanegashima`, or says how deorbit propellant is checked.

- Vehicle: `design_parametric_vehicle` accepts `heatshield: {diameter_m, ablator_mass_t, lift_to_drag (0 to 0.65), has_chutes}` and is described as a "reentry capsule" designer (SCHEMA; ACTIONS_REF line 78). The `heatshield` module (1.2 t, $12,000, `aerobrake_shielding` 1.0; CAT) is the other route. **[U]** Whether a module-built assembly gets parachutes. The lifter's upper stage has no heatshield.
- Limits (SKILL lines 269 to 273): ablation above 140 kW/m², burn-through if the ablator is gone above 220 kW/m²; peak load ≤ 14.5 g; touchdown ≤ 8.0 m/s; parachutes alone land ≤ 14.0 t on Earth.

**Sale.** `spot_trade` with `node_id` an Earth spaceport (or `"earth"`), the commodity and `delta_tonnes < 0` (ACTIONS_REF line 179). It sells "physically returned provenance-backed" exports; proceeds integrate `P = P_base / (1 + 0.65 × Q_world / Q_cap)` (SKILL lines 353 to 358). `Q_cap` is 123.7 t now and supply 0 (MC `macro_snapshots`, tick 3861). **[I]** Product made in orbit from Earth feedstock counts as off-Earth provenance. **[U]** CAT `economy.market.orbital_earth_return_discount` is 0.18 and no doc explains it; if it is a haircut, proceeds fall 18%.

## 2. Smallest mission

**Node: `leo_freeflyer`** (560 km, 28.5°). From Tanegashima (30.4°N, corridor 45° to 165°; CAT `earth_spaceports[id=earth_tanegashima]`) the launch is due east, azimuth 90.0°, inclination 30.4°, plane change **251 m/s** (`astro/azimuth.py` `solve_corridor`; formula SKILL line 212). `leo_return` needs azimuth 46.0° and 0 m/s. The upper stage had 7.9 to 8.5 t of hydrolox left on six flights with 11 to 12.3 t kits (MC `flights.propellant_remaining_t`), about 1,250 m/s with a 13.5 t load **[I, rocket equation at 450 s, dry 9.99 t + 1.4 t bus]**. The teammates' config already targets `leo_freeflyer` with 12.6 t (`config/match.toml` lines 9, 13).

**Lifter capacity: 13.5 t** (`controller/missions.py` line 53, `cargo_capacity_t`; the controller rejects more at line 251). Kit and cargo count together (line 248).

**Factory kit `zg-fab`, 9.05 t, $99,000** (CAT `modules[]`; 0.9 × import per research 16):

| Module | Count | Mass t | Import $ | Draw kW | Heat kW | Reject kW |
|---|---:|---:|---:|---:|---:|---:|
| `frame_orbital` | 1 | 3.0 | 34,000 | 4 | 3 | 6 |
| `shipyard_core` | 1 | 4.2 | 52,000 | 24 | 22 | 10 |
| `solar_array` | 1 | 0.85 | 15,000 | 0 (120 kW generated) | 4 | 0 |
| `radiator` | 1 | 1.0 | 9,000 | 1.5 | 0 | 180 |
| Total | | 9.05 | 110,000 | | | 196 |

- Power: 4 + 24 × 1.40 + 1.5 = 39.1 kW **[I, the multiplier applied to the core]** against 120 × 0.66 sunlit × 0.913 flux = 72 kW average (SKILL line 334; CAT `nodes[id=leo_freeflyer].solar_flux`). One array is enough. Batteries: 90 kWh (frame 50, core 40).
- Heat: 3 + 22 × 1.15 + 4 = 32.3 kW. Rule: `Q_rad = P_rad_cap × louver × (T_bus⁴ − T_sink⁴) / 9.19e9`, sink up to 265 K in sunlit LEO (SKILL lines 335 to 337). At 300 K the 196 kW of capacity rejects 68 kW; the bus settles near 285 K **[I]**. Without the radiator 16 kW of capacity rejects 16 kW at 345 K, so **one radiator is required**.

**Feedstock** (Tanegashima mids, CAT `spot_prices_by_hub.earth_tanegashima`: `refined_rare` $58,500/t, `silicon` $1,620/t, `water_ice` $105/t; ask 1.07 × mid, SKILL line 351): the biopharma mix is 20% `refined_rare`, 16% `silicon`, 64% `water_ice` by mass and costs **$12,868 per tonne**. **[U]** Whether `refined_rare`, an export commodity, can be bought on Earth at all.

**Return capsule.** Upper bound from catalog parts: `frame_orbital` + `heatshield` + `thruster` = 5.6 t, $67,000 import, **$60,300**. The preferred build is a `design_parametric_vehicle` capsule with `heatshield: {diameter_m: 4.0, ablator_mass_t: 0.6, lift_to_drag: 0.3, has_chutes: true}` and one small hydrolox stage; its mass and price cannot be derived from the catalog **[U]**, so the plan budgets the 5.6 t and $60,300 **[A]**. Deorbit from 560 km to a 60 km perigee costs 144 m/s **[I]**, about 0.35 t of hydrolox for a 10.5 t capsule, taken from the spent upper stage with `refuel_assembly` `from_assembly_id` (ACTIONS_REF line 160). Product and capsule share the node, so no docking.

**Launches: two.** Factory plus capsule is 14.65 t, over the 13.5 t cap.

| | Launch 1 | Launch 2 |
|---|---|---|
| Kit | `zg-fab` 9.05 t | capsule 5.6 t **[A]** |
| Feedstock cargo | 4.45 t (0.89 `refined_rare`, 0.71 `silicon`, 2.85 `water_ice`) | 7.9 t (1.58, 1.26, 5.06) |
| Biopharma made | 1.60 t | 2.84 t |

Entry mass 5.6 + 4.45 = 10.1 t, under the 14.0 t parachute limit.

**Cash cost, about $847K:** two lifters $133,342 + $137,639 (research 16 §2); fuel 2 × $125K **[A, range $103K to $148K]**; factory $99,000; capsule $60,300 **[A]**; feedstock 12.35 t × $12,868 = $158.9K; stands 3 × $2,000 + 2 × $750 = $7.5K. Launch 1 alone is about $417K. Cash after both: about $0.27M, just above the $260K reserve (`config/match.toml` `cash_reserve_usd`).

## 3. Timeline and money

Ticks from go (T) **[A unless cited]**:

| Step | Ticks | Basis |
|---|---:|---|
| Checks, capsule design, site program, stands | T to T+500 | about 20 minutes of people time at 2.5 s per tick |
| Launch 1: build, fuel, fly, deploy, bind | T+500 to T+530 | our launches were 13 to 16 ticks apart (MC `flights`, ticks 1367 to 1459); clear-weather odds 0.74 (CAT) |
| First batch, 1.60 t | T+530 to T+536 | warm-up 0.38, 0.535, 0.69, 0.845, 1.0 of 1.25 t per tick |
| Launch 2 and second batch, 2.84 t | T+536 to T+570 | |
| Refuel, deorbit, reentry, sale | T+570 to T+580 | reentry lasts 1,070 to 1,980 s in the twin, under one tick |

First sale about **T+580** (tick 4700 for a go at tick 4100). Tools-down is tick 5757.

- **Sale:** 4.45 t × $241,800 through the curve at `Q_cap` 124 t = **$1.063M** ($0.87M if the 0.18 discount is a haircut **[U]**). Our own sale lowers the price by 2.3%.
- **After one cycle:** cash +$216K, factory appraised at 0.88 × $99,000 = $87K (research 16 §2): **NEV about $1.49M**.
- **Further cycles** (relaunch the capsule with 7.9 t of feedstock): cost about $369K, revenue about $683K, **+$0.31M each [I]**, about 120 to 150 ticks each **[A]**. Three to six more fit before tick 5757 if a person approves each plan: **$2.4M to $3.4M by tools-down [A]**. After tools-down nothing can fly the return leg, so the total by tick 10080 is the same plus the factory's appraisal while it lives.

**NEV if a step fails** (from $1.19M):

| Failure | NEV |
|---|---:|
| Launch 1 lost | about $0.78M |
| Factory deployed but makes nothing (disturbed, recipe refused) or dies early | about $0.78M to $0.86M; stop before launch 2 |
| Factory dies after the product is made | as success minus $87K **[I, product is node inventory]** |
| Reentry fails with all 4.45 t aboard | about $0.43M |

**Against research 16.** Beamed energy fell from $328 to $229/MWh and compute from $145 to $118 between ticks 3471 and 3831 (MC `macro_snapshots`); a beam bus now earns about 2.97 × $229 = $680 per tick and still needs thousands of ticks alive, where our record is 0 of 6 after 316 ticks. Zero-g needs about 15 ticks alive per batch and sells at an untouched base price, but depends on four unknowns and on people being present. Beam is the only option that keeps earning after 3:00 PM.

## 4. Software gap

**Works today**

- `LaunchMission` (`controller/missions.py` lines 234 to 541) builds a lifter and a packed kit, buys and loads fuel, launches with `kits` and `cargo` (lines 428 to 433), deploys, binds a site program and sets `enabled` and `duty_cycle` (lines 498 to 513). The kit is configuration: `[payload]` `frame`, `modules`, `site_script` (`config/match.toml` lines 50 to 57).
- Destination and plane-change check (lines 262 to 264, 680 to 706).
- `Policy._macro_sell` (`controller/policy.py` lines 569 to 598) sells the three zero-g goods from home-spaceport inventory with `spot_trade`; it is off (`config/match.toml` `[macro_sell] enabled = false`).
- The approved-plan executor accepts all 48 action kinds, waits on receipts or a `flight_playback` outcome, and requires `approved_by` (`controller/plans.py` lines 1 to 60, 100).
- `flight_sw/reentry_capsule_v1.py`: passes `tools/lint_vm.py` (no docstrings, no tuples, `telem.get`; 1,444 B) and lands in the local twin (`sim/flight_twin.py` lines 498 to 571). My runs: 6, 9 and 13.5 t at entry angles −1.5°, −3.5° and −6° all land at 4.6 to 6.9 m/s, peak 4.8 to 11.0 g, ablator use at most 0.12 of 0.6 t; 30 of 30 dispersion seeds at 9 t; 15 t crashes (no parachutes above 14 t). The twin's parachute model and entry state are the teammates' own picks (lines 15 to 17), and `matchkit_docs/06_vehicles.md` line 21 lists the script as "not qualified for the match". It has never been uploaded or run on the stand.

**Missing**

1. A site program that returns `"recipe": "zero_g_biopharma"`. No file in `site_sw/` sets `recipe`. Copy `site_fdir_v4.py`, add the key, and do not command `evade_conjunction` while a batch runs **[I]**. The site twin has no recipe model (`sim/site_twin.py` line 99).
2. The controller's `set_policy` sends no `recipe` (line 512); the site program or a plan must.
3. A capsule blueprint, and a stand run of phase `atmospheric_reentry` ($2,000) against it.
4. The whole return leg: `refuel_assembly` from the upper stage, `bind_flight_software` for `atmospheric_reentry`, the orbit-to-Earth `launch_transit`, and the sale. No mission state covers it; `controller/` contains no reference to reentry.
5. `[relaunch] scrap_spent_stage = true` (`config/match.toml`) scraps the upper stage that holds the deorbit propellant; it must be false for these flights.
6. The live controller build carries flight scripts the real server rejects; the fixed build must be live before launch 1.

**Human gates:** the go decision and the spend; each one-off plan (`approval.approved_by`); the stand results; the decision to fly launch 2 after reading factory telemetry. `weather_override` is never automated (`plans.py` line 118).

## 5. Recommendation

**Conditional go**, staged as above, with biopharma at `leo_freeflyer`.

First three actions:

1. `spot_trade` `{node_id: "earth", commodity: "refined_rare", delta_tonnes: 0.01}` (about $626): proves the feedstock can be bought. A refusal ends the mission for under $1K.
2. `design_parametric_vehicle` for the capsule, then `run_flight_qualification` with phase `atmospheric_reentry` and `reentry_capsule_v1.py` ($2,000): proves the vehicle and program, and shows the capsule's mass and price.
3. `register_blueprint` `{name: "zg-fab", frame: "frame_orbital", modules: ["shipyard_core", "solar_array", "radiator"]}` and `upload_site_autonomy` of the recipe program (run it on the $750 autonomy stand first), then launch 1 through the controller.

Decide before 3:00 PM:

- Go or no-go on launch 1 by about tick 4300, so that the first sale and at least one more cycle fit before tick 5757.
- Who writes and approves the return plans.
- Whether zero-g replaces the beam bus for the next launch or runs beside it; cash covers two launches, not three.
- Whether to stop zero-g at tools-down, leaving the factory as an appraised asset, or to spend the last launch on a beam bus that earns unattended.

## Not verified

- Whether `refined_rare` can be bought on Earth, and the non-propellant price impact (SKILL line 351 names only xenon, metals and parts for `k = 0.0052`).
- What sets `microgravity_disturbed_tick`, and whether a disturbed tick stops production or only blocks the export.
- That recipe quantities are per tick, and that inputs and outputs live in node inventory at a non-hub node (storage limits: `hub_base_storage_t` 65, `outpost_base_storage_t` 32, CAT `economy.company`).
- The orbit-to-Earth transit: accepted destinations, how propellant is checked, whether a 28.5° orbit can land at 30.4°N (15 spaceports lie within ±28.5°; `earth_surface_transfer` keeps provenance, ACTIONS_REF line 148), and where the capsule and cargo end up.
- The capsule's mass and build price, and whether a kit can hold a parametric vehicle.
- `orbital_earth_return_discount: 0.18`.
- Fuel price today, and every tick count in §3.
- The RFP `zero_g_semiconductor_return` ($920,000 for 6.0 t, delivery by tick 8880) closed for bids at tick 640 with no bids (`real_rfps.json`); it pays nothing now.

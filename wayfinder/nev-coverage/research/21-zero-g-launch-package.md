# 21: Zero-g launch package, prepared in simulation

Ticket: [21-zero-g-launch-package](../issues/21-zero-g-launch-package.md). Follows [research 19](19-zero-g-manufacturing-mission.md). Prepared at ticks 4146 to about 4250 (Dec 12 2026). **Nothing was sent to the game:** no actions, no stands, no MCP tools, no match-server calls. The VM was read only (one tar of `team-sample/`, three read-only mission-control SQL queries).

Everything is under `/tmp/zg-package/` on the Mac. `team-sample/` there is a fresh snapshot of the VM's copy (beam-bus `match.toml`, strict linter). Labels: **[A]** assumption, **[I]** inference, **[U]** unknown.

## Update at about tick 4450: the full mission no longer fits the cash

This section supersedes the cost, configuration and go/no-go parts below. New facts came from the main agent: a launch at tick 4182 destroyed the lifter because `ascent_v1.py` reads `body_mu_m3_s2`, which the live flight computer no longer supplies; the booster core is gone, so a lifter costs about $179K; cash is $864.7K; the beam kit was refused on Earth. Sources: the live manual fetched 22:05 UTC (`/tmp/main-scratch/SKILL.live.md`, "LIVE") and the controller code pulled 21:54 UTC (`/tmp/ts-live/team-sample/controller/`). Nothing was sent to the game.

**Verdict: no.** Two launches cost about $940K against $864.7K of cash. The full plan runs only on about $80K of credit with no reserve, or about $340K to keep the $260K reserve. Launch 1 alone fits ($391K left) but earns nothing, because the product cannot come home without launch 2. The sheet is `/tmp/zg-package/GO_NOGO.md` (revision 2).

| Step | Cost | Cash after |
|---|---:|---:|
| Feedstock test, blueprints, site upload | $0.6K | $864.1K |
| Reentry stand, autonomy stand, the controller's ascent stand | $4.8K | $859.3K |
| Launch 1 (lifter $179K, fuel $125K **[A]**, kit $99.0K + $7.9K insurance, feedstock $57.3K) | $468.2K | $391.1K |
| Launch 2 (capsule $60.3K **[A]**, lifter $179K, fuel $125K **[A]**, feedstock $101.7K) | $466.0K | −$74.9K |
| Sale of 4.45 t | +$1,066K | about $990K, less about $17K of credit cost |

- Full success: NEV about $1.06M against $864K for doing nothing. Launch 1 lost: about $436K. No product: about $478K. Return or sale fails: about $0, with a debt of about $90K.
- It needs better than about four chances in five of full success to beat doing nothing **[I]**, with five unknowns open.
- Latest starts **[A]**: checks and `ascent_v2.py` ready by tick 5129, launch 1 confirmed by 5369, launch 2 by 5567, the return plan approved by 5735.

**Live contract check** (`live_contract_check.txt`)

- `reentry_capsule_v1.py` reads `alt_m`, `v_radial_ms` and `g_load`. All three are in LIVE §6.2 (line 396 to 397). **No `reentry_capsule_v2.py` is needed.**
- `site_zg_fab_v1.py` reads 20 keys. All are in LIVE §6.3 (lines 409 to 410).
- Reentry twin rerun with the telemetry restricted to the LIVE §6.2 keys (only `body_mu_m3_s2` was withheld), 30 seeds each: 9.3 t lands 30 of 30 (4.88 g, 5.73 m/s, 0.536 t of ablator left); 12.0 t lands 30 of 30 (4.95 g, 6.51 m/s, 0.525 t left).

**Destination: `leo_freeflyer`.**

- The live manual does not say which nodes give undisturbed microgravity; line 349 is the only rule and it names no node. It says nothing about returning to Earth from either node. `leo_freeflyer` is the node the catalog names "LEO Clean Microgravity Zone", and its collision risk (19% to 26%) lets the site program run without evading, where `leo_return` (85% to 100%) would have it evade every tick **[I]**.
- The price is a 251 m/s plane change plus the climb to 560 km on an unflown `ascent_v2.py`, and a 28.5° orbit that never passes over Tanegashima at 30.4°N **[U]**. `leo_return` has neither problem, and is where our six buses died.

**Configuration for the live controller** (`match_toml_launch1.toml`, a full replacement file; loads with the pulled `controller.config.load`, `config_load_check.txt`)

- The live controller can now fly launch 1 from configuration: `[payload] cargo` is bought with the fuel and sent on `launch_transit` (`policy.py` lines 119 to 122, `missions.py` lines 356, 448 to 449), and `[payload] recipe` is added to `set_policy` (`missions.py` lines 530 to 531).
- Keys: `[payload]` `zg-fab` with `cargo = {refined_rare = 0.89, silicon = 0.712, water_ice = 2.848}`, `recipe = "zero_g_biopharma"`, `allow_credit = false`; `[launch]` `require_confirm = true`, `payload_t = 13.5`, `ascent_script = "flight_sw/ascent_v2.py"` and `booster_script = "flight_sw/booster_asds_v2.py"` as placeholders; `[qualify] hitl_enabled = true`; `[relaunch] enabled = true`, `scrap_spent_stage = false`.
- `max_missions` must be set to the stored `policy:relaunch_count` plus one so exactly one launch can start (`policy.py` lines 67 to 69). I could not read that counter; the file keeps the live value 7 and relies on `require_confirm`.
- Not checked: whether the fleet-health gate (`policy.py` lines 70 to 77) holds the launch; a failed earlier mission also blocks until a person clears it (lines 61 to 66).
- The controller still cannot build the capsule (a parametric vehicle) or fly launch 2's return; launch 2 needs an approved plan.

**Return leg after people leave** (`plan_d_return_leg.json`, `approved_by` null; accepted by `controller.plans.validate` once approved; every action field is in the live schema)

- Yes, one plan can do it: a running plan never expires, steps wait on `target_tick`, on `receipt(step).ok`, and on a `flight_playback` outcome (`plans.py` lines 266 to 300).
- Steps: `prep` at tick 5740 (`upload_flight_software`, `bind_flight_software` for `atmospheric_reentry`, `refuel_assembly` of 0.6 t from the upper stage); `depart` (`launch_transit` to `earth_tanegashima`, `tof_hours` 0.76, `hohmann`, `entry_fpa_deg` −3.5, 4.4 t of cargo), confirmed by flight playback; `sell` (`spot_trade` −4.4 t).
- What it cannot express:
  1. **Waiting on inventory.** Preconditions read only cash, tick, debt, transit count and home weather (`plans.py` lines 59 to 65). The cargo tonnage is fixed in advance; if less product exists the departure is rejected, retried once and the plan fails.
  2. **Assembly ids.** The capsule and upper-stage ids exist only after launch 2, so the placeholders must be filled in and the plan approved between launch 2's deploy and tick 5757. The playback check matches on the exact `assembly_id` (lines 307 to 317).
  3. **The reentry outcome string.** The step waits for `outcome == "success"`; what a reentry playback reports is **[U]**. Turning on `[macro_sell]` before leaving is the backstop: it sells landed zero-g goods on its own (`policy.py` `_macro_sell`).
  4. Any branch or second attempt after a failure.

## Summary

- **Passed in simulation:** the factory site program (strict linter; all eight local twin scenarios; contract check), the capsule action body (every field against the live schema), the reentry at 9.1, 10.1 and 12.0 t (30 of 30 seeds each), the ascent at 13.5 t and 11.5 t due east (90 of 90 to orbit, 90 of 90 boosters landed each), the three plan files (accepted by the controller's validator once `approved_by` is set, rejected while it is null), and the launch-1 config (loads).
- **Failed or not covered:** the ascent margin does not survive a repeat of flight 7 at 13.5 t. The controller cannot put feedstock cargo into `launch_transit` from configuration, and has no return leg. The twins model no recipe, inventory, microgravity, chute or transit rule of the server.
- **Cost:** $3.4K of checks, $422.5K for launch 1, $424.6K for launch 2; about $850K in all. Stop points and NEV per outcome are in `/tmp/zg-package/GO_NOGO.md`.
- **Ask for launch permission by tick 5369** for a first sale before tick 5757 **[A]**.

## 1. Factory site program: `site_zg_fab_v1.py`

`site_sw/site_fdir_v4.py` with three changes, stated in the file header:

1. Every command carries `"recipe": "zero_g_biopharma"` (actuator key, live SKILL line 412; recipe id, catalog `recipes[7].id`).
2. `DUTY_CAP` is 1.0 instead of 0.7: the factory draws about 39 kW against about 72 kW average (research 19 §2). The single-loop cap of 0.55 and every thermal and power cut are unchanged.
3. Evasion. v4 evades when `collision_risk_pct > 0.8`; on the real server that value is a percentage (26.1 at `leo_freeflyer` in the catalog), so v4 would evade every tick. An evasion burn is the likeliest thing to set `microgravity_disturbed_tick` **[I, undocumented]**. This program evades on `in_conjunction`, on risk ≥ 60, or on risk above 1.2 that has doubled against its own slow baseline. Setting `RISK_ALWAYS = 0.8` restores v4's behaviour. **This trades some debris protection for undisturbed ticks; a teammate should accept that trade.**

| Check | Result |
|---|---|
| `tools/lint_vm.py` (strict: no docstrings, no tuples) | OK, `step_site`, 5,358 B of 24,576 B |
| `lunar_night`, `cme_storm`, `silica_glaze`, `kessler_debris`, `orbital_conjunction`, `coolant_leak` | survived, min health 0.995, 0 overheat ticks, no faults |
| `cryo_boiloff` | survived, min health 0.899 (v4: 0.899) |
| `high_heat` | survived, min health 0.995, 72 of 72 ticks above the overheat line, final 358.8 K (v4: identical) |
| Contract check (attach and creep on one loop, null telemetry) | ok |
| Peak ops per tick | 604 of 2,400 |

**The site twin does not model:** recipes (`recipe` is ignored; `recipe_energy_mult` is fixed at 1.0, `sim/site_twin.py` line 99), inventory or feedstock, product output, `microgravity_disturbed_tick`, or the factory's real power and heat (it uses an assumed 60 kW rig, lines 37 to 39). Its conjunction scenarios use risk 0.3 with spikes to 2.5 and `in_conjunction` always false (lines 72, 112), not the real percentage scale. So the twin shows the survival logic still works; it says nothing about whether the factory produces.

## 2. Capsule

`/tmp/zg-package/capsule_design_parametric_vehicle.json`:

```json
{"kind": "design_parametric_vehicle", "name": "zg-capsule-v1", "frame": "frame_orbital",
 "stages": [{"name": "Deorbit-S1", "propellant": "hydrolox", "propellant_mass_t": 0.6, "engine_count": 1,
             "thrust_per_engine_kn": 20.0, "nozzle_expansion_ratio": 20.0, "reusable": false, "dry_mass_t": 0.0}],
 "heatshield": {"diameter_m": 4.0, "ablator_mass_t": 0.6, "lift_to_drag": 0.3, "has_chutes": true},
 "solar_area_m2": 6.0, "radiator_area_m2": 4.0, "cargo_capacity_t": 5.0}
```

- **Schema:** every key is a field of `design_parametric_vehicle`, `StageSpec` or `HeatshieldSpec`; every range holds (propellant in `enums.propellants`, 0.1 < propellant ≤ 650 t, 1 to 33 engines, 0.05 < thrust ≤ 5,000 kN, expansion ratio 8 to 120, lift-to-drag 0 to 0.65); the design does not trip the `vacuum_only` auto-enforcement. 0 failures (`schema_validation.txt`).
- **Mass:** stage dry 0.623 t by the formula on live SKILL line 329, plus 0.6 t of ablator. The frame's contribution is **[U]**: loaded mass with 4.45 t of cargo is 6.3 t if the frame adds nothing and 9.3 t if it adds `frame_orbital`'s 3.0 t. Deorbit capability 298 to 449 m/s against 144 m/s needed.

**Reentry twin**, `flight_sw/reentry_capsule_v1.py`, default entry (120 km, 1.03 × v_circ, −3.5°), 30 dispersion seeds per mass:

| Loaded mass | Landed | Peak g | Peak heat flux | Ablator left (of 0.6 t) | Touchdown |
|---:|---:|---:|---:|---:|---:|
| 9.1 t | 30 / 30 | 4.87 | 1,087 kW/m² | 0.537 t | 5.60 to 5.67 m/s |
| 10.1 t | 30 / 30 | 4.90 | 1,143 kW/m² | 0.533 t | 5.90 to 5.97 m/s |
| 12.0 t | 30 / 30 | 4.95 | 1,243 kW/m² | 0.525 t | 6.43 to 6.51 m/s |
| Limit (live SKILL lines 269 to 273) | | ≤ 14.5 | none; ablation above 140, burn-through only with no ablator above 220 | > 0 | ≤ 8.0 m/s, ≤ 14.0 t on chutes |

At 10.1 t the entry angle can range from −1.5° (4.9 g, 0.508 t left) to −6.5° (12.3 g); stay at or shallower than −5° (8.3 g). The spread across seeds is tiny, which says the twin's dispersion barely perturbs a reentry, not that the real one is this repeatable. The twin's chute model (14 t lands at 7 m/s, opens below 7 km and 250 m/s) and entry state are the teammates' own picks (`sim/flight_twin.py` lines 15 to 17).

## 3. Ascent for launch 1

Local sweep, `flight_sw/ascent_v1.py` and `booster_asds_v1.py`, Tanegashima (30.4°N, 35 m), azimuth 90°, 30 seeds × shear 0, 15, 30 m/s:

| Stack | To orbit | Boosters landed | Upper-stage propellant left: min / median | Min by shear 0 / 15 / 30 | Parking orbit |
|---:|---:|---:|---:|---:|---|
| 13.5 t (kit 9.05 + cargo 4.45) | 90 / 90 | 90 / 90 | 6.46 / 10.62 t | 9.28 / 8.91 / 6.46 t | periapsis ≥ 175 km, apoapsis 212 to 279 km |
| 11.5 t (kit 9.05 + cargo 2.45) | 90 / 90 | 90 / 90 | 8.08 / 12.28 t | 10.92 / 10.51 / 8.08 t | periapsis ≥ 176 km, apoapsis 214 to 281 km |

**Requirement, strict:** plane change 251 m/s (`astro/azimuth.py`; live SKILL line 212) plus the climb from a 175 km circular orbit to 560 km, 219 m/s by Hohmann, burned separately: **470 m/s**. Our real flights also parked at about 181 to 189 km by 237 to 271 km (MC `flights.diagnostic`), not at 400 km. **[U]** The server's flight diagnostic reports only the plane-change Δv; whether it charges the climb is not documented.

**Capability**, Tsiolkovsky with 450 s (the catalog `thruster` value; the live SKILL table gives 455 s for hydrolox), end mass = upper stage dry 9.99 t + bus 1.4 t (blueprint, `sim/flight_twin.py` lines 36 to 41) + stack:

| Case | Propellant left | Δv available | Against 470 m/s | Against 251 m/s only |
|---|---:|---:|---:|---:|
| 13.5 t, twin worst seed | 6.46 t | 1,018 m/s | 2.2 × | 4.1 × |
| 11.5 t, twin worst seed | 8.08 t | 1,335 m/s | 2.8 × | 5.3 × |
| 13.5 t, scaled from real flights 2 to 6 (about 8.2 t left at 12 t, azimuth 46°) **[I]** | about 7.7 t | about 1,190 m/s | 2.5 × | 4.7 × |
| 13.5 t, **flight 7 repeated** (1.98 t left) | 1.98 t | 338 m/s | **0.72 ×, short** | 1.35 × |
| 11.5 t, flight 7 residual scaled for the lighter stack **[I]** | about 3.2 t | about 577 m/s | 1.2 × | 2.3 × |

**Verdict:** a normal ascent covers the plane change and the climb at 13.5 t with more than twice the need. A repeat of flight 7 does not: it burned 10,501 m/s in 664 s where flights 2 to 6 burned about 9,640 m/s in about 562 s, and the diagnostic gives no cause **[U]**. The twin never reproduces it (worst case 6.46 t). If the team wants to survive a flight-7 ascent, fly the 11.5 t stack (2.45 t of feedstock, 0.88 t of product from launch 1). What the server does when the upper stage cannot pay the plane change is **[U]**; the controller refuses to launch below 1.1 × the plane change on its own sweep (`controller/missions.py` lines 262 to 264).

## 4. Actions for approval (not sent)

Plan files in the controller's approved-plan format, `approved_by: null`, `expires_tick: 5400`. `controller.plans.validate` rejects each as it stands ("plan is not approved") and accepts each once a name is filled in (`plan_validation.txt`).

| File | Actions | Spend cap |
|---|---|---:|
| `plan_a_feedstock_test.json` | `spot_trade` `earth` `refined_rare` +0.01 t (about $626) | $2,000 |
| `plan_b_blueprints.json` | `design_parametric_vehicle` `zg-capsule-v1`; `register_blueprint` `zg-fab` (`frame_orbital`; `shipyard_core`, `solar_array`, `radiator`) | $1,000 |
| `plan_c_site_upload.json` | `upload_site_autonomy` `site_zg_fab_v1` (upload only, nothing bound) | $1,000 |

Stand requests, as wrapped JSON bodies with the fee, for a teammate to send by hand:

| File | Request | Fee |
|---|---|---:|
| `stand_flight_reentry.json` | `POST /v1/company/test-stand/flight`: `zg-capsule-v1`, `atmospheric_reentry`, `payload_mass_t` 4.45, `entry_fpa_deg` −3.5, seed 7, the reentry script. Needs plan b first. | $2,000 |
| `stand_autonomy_site.json` | `POST /v1/company/test-stand/autonomy`: the site program, `orbital_conjunction`, 72 ticks, seed 42 | $750 |

Whether blueprint and upload actions carry a fee is not stated in the docs; none was charged for ours before **[I]**.

## 5. Controller configuration for launch 1

`/tmp/zg-package/match_toml_launch1.toml` holds the keys; merged into a copy of today's `match.toml` it loads with `controller.config.load` (`config_load_check.txt`: kit 9.05 t, $110,000 import).

- `[payload]`: `name = "zg-fab"`, `frame = "frame_orbital"`, `modules` = one each of `shipyard_core`, `solar_array`, `radiator`, `site_script = "site_sw/site_zg_fab_v1.py"`, `insured = true`, `duty_cycle = 1.0`, `relaunch_modules` the same, `first_flight = false`, `cash_reserve_usd = 260000`.
- `[launch]`: `destination_node = "leo_freeflyer"` (already set), `payload_t = 13.5`.
- `[relaunch]`: `enabled = false`, **`scrap_spent_stage = false`** (the spent upper stage holds the capsule's deorbit propellant).
- `[macro_sell]`: `enabled = false` until the capsule has landed.

**Applying it without a reset.** `playbook/remerge.sh` rebuilds `match.toml` from four other files, none of which holds this payload (research 18, "Remerge warning"). Do not run it. Edit `team-sample/config/match.toml` directly, copy `site_zg_fab_v1.py` into `team-sample/site_sw/`, and recreate the controller with `CONTROLLER_CONFIG=config/match.toml CONTROLLER_HITL=0 docker compose up -d --no-deps --no-build --force-recreate team-controller` (research 18). The site script has to be inside the image the controller runs, so the image needs a rebuild first **[I]**. This replaces the teammate's beam-bus payload: the two missions cannot share one controller config.

**What the controller cannot do for this mission**

1. **Feedstock cargo.** `LaunchMission` sends `launch_transit.cargo` only from mission data (`controller/missions.py` lines 432 to 433), and only the RFP delivery policy writes that data (`controller/policy.py` lines 397 to 414). No config key reaches it, and nothing buys the feedstock. Either a small code change adds a cargo key, or launch 1 runs as an approved plan modelled on `plans/examples/second_launch.json` (build, fuel, feedstock `spot_trade`, bind, `launch_transit` with `kits` and `cargo`, `deploy_kit`, `bind_site_autonomy`), which gives up the controller's local qualification, shear check and retry logic.
2. **Recipe in `set_policy`.** It sends `enabled` and `duty_cycle` only (line 512); the site program sets the recipe instead.
3. **The capsule.** `[payload]` builds module blueprints with `register_blueprint`; it cannot build a parametric vehicle as a kit.
4. **The return leg.** No state covers `refuel_assembly` from the upper stage, binding `atmospheric_reentry`, the orbit-to-Earth `launch_transit` or the sale; `controller/` has no reference to reentry. `qualify.py` runs the stand for `ascent` only (line 64).
5. **The gate after deploy.** Nothing reads `inv_zero_g_biopharma`; a person must.

## 6. Go/no-go sheet

`/tmp/zg-package/GO_NOGO.md`: cost by step, what each check resolves, six stop points, NEV per outcome, and latest start ticks. Headlines: success about $1.50M (about $1.35M with the lighter launch 1); launch 1 lost about $0.81M; no product about $0.86M; reentry or sale fails about $0.43M; nothing launched $1.19M.

## The three unknowns only a real action can resolve

1. **Can `refined_rare` be bought on Earth?** The $626 test trade answers it.
2. **Does the factory produce at `leo_freeflyer`?** What sets `microgravity_disturbed_tick` is undocumented; only launch 1 and its telemetry answer it.
3. **Is the return accepted and paid?** The orbit-to-Earth `launch_transit` (destination, propellant check, a 28.5° orbit against a 30.4°N pad), chutes on this capsule, and whether `orbital_earth_return_discount: 0.18` cuts the sale. The reentry stand answers the physics; only the real return answers the rest.

## Files

`site_zg_fab_v1.py`, `capsule_design_parametric_vehicle.json`, `plan_a_feedstock_test.json`, `plan_b_blueprints.json`, `plan_c_site_upload.json`, `plan_d_return_leg.json`, `stand_flight_reentry.json`, `stand_autonomy_site.json`, `match_toml_launch1.toml` (revision 2), `GO_NOGO.md` (revision 2); evidence in `sim_results.txt`, `ascent_sweep_az90.json`, `schema_validation.txt`, `plan_validation.txt`, `config_load_check.txt`, `live_contract_check.txt`; scripts `analyse.py`, `build_package.py`, `update2.py`. The ascent sweep in §3 used `ascent_v1.py`, which no longer flies on the live server; rerun it on `ascent_v2.py`.

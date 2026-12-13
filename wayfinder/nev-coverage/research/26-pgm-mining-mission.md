# 26: Can we mine platinum-group metals and sell them on Earth before tick 10080?

**No. A PGM sale before tick 10080 is not physically reachable: probability under 0.1%.** No PGM deposit is known to us or to anyone public. The recipe only runs on a metallic asteroid, and the two bodies the catalog marks as metallic (16 Psyche and 1986 DA) are 2.5 to 4.3 AU away. Starting now, the cheapest round trip that is back before the end needs 19.7 km/s after low orbit for 1986 DA and 25.9 km/s for Psyche. Our proven upper stage has about 1.3 km/s left in low orbit with a full load. Carrying a mine out and 10 t back on those trajectories needs about 3,200 t in low orbit: about 237 Starter launches, about $51M, against $7k cash and $1.58M of unused credit. The last departure that a chemical rocket could have flown left low orbit around tick 5,400 to 6,400. The whole chain beyond low orbit (transit, landing, mining, lift-off, high-speed reentry) is also unproven on the live server. What can be shown today is a lander program passing the official stand on the PGM body ($2,000 a run), nothing more.

Read-only study at ticks 7432 to 7640 (Dec 12 2026). Nothing was sent to the game and no `/v1/company/*` call was made. "Manual" is `/tmp/main-scratch/SKILL.live.md` (identical to the live `/SKILL.md` at tick 7432). "Schema" is the live `/v1/schema`. "Catalog" is the live `/v1/catalog` at tick 7432. "DB" is the team database on the VM. **[I]** marks inference, **[U]** something no source answers.

| Step | Hardware | Software and stand | Cost | Ticks | Proven? |
|---|---|---|---|---|---|
| 1. Find a deposit | `sensor_suite` (0.8 t, $15k) at the body | `scan_surface_swathe`; assay level rises every 6 ticks on site | part of the rig | 6 per level, after arrival | No. DB: 0 scans, 408 assays, all Earth, all empty |
| 2. Reach low orbit | Starter Lifter Mk-I, 13.5 t per flight | `ascent_v2.py` + booster program | $216k per flight | 13 to 16 per flight | **Yes** |
| 3. Assemble and fuel in orbit | stages and tanks, 3,200 t in total | `orbital_docking` program for `dock_assemblies`; `transfer_propellant`, `refuel_assembly`, `buy_depot_fuel` | about $51M of launches | about 237 flights | No. `docking_vbar_v1.py` ran in our twin only. Public book holds 1.2 t of LH2 |
| 4. Leave low orbit | three hydrolox stages, 16.3 km/s | `launch_transit` with `destination_node`, `tof_hours`, `transfer_mode`; no flight program **[I]** | in step 3 | 1,280 (tick 7700 to 8980) | No. Nobody on the team has flown an orbital leg |
| 5. Land | lander stage with legs | `powered_descent` program with `anchor_grapple`; stand `phase: powered_descent`, `body_node_id: nea_1986da` | $2,000 per stand run | under 1 | No. `lunar_descent_v1.py` ran in our twin only, on the Moon |
| 6. Deploy the mine | kit: `frame_static`, 2 `extractor`, `processor`, `sensor_suite`, `radiator`, `battery_bank`, 6 `solar_array`; 21.1 t | `deploy_kit`, `bind_site_autonomy`, `set_policy`; site program on the autonomy stand ($750, `silica_glaze`) | about $194k **[I]** | 1 to 2 | Kit build, deploy and bind: yes, in low orbit. Mining program: none exists |
| 7. Extract | 2 `extractor`, 2.4 t per tick each | site program returns `extract_target`, `drill_rpm` | none | with step 8 | No |
| 8. Refine | `processor` | recipe `carbonyl_pgm_refining`: 0.6 `rare_earths` + 2.4 `regolith` gives 0.28 `pgms` + 1.15 `metals` | none | about 40 for 10 t | No |
| 9. Load and lift off | return craft: `frame_orbital` + `thruster` + `heatshield`, 5.6 t dry, 17.9 t of hydrolox | `launch_transit` with `cargo: {"pgms": 10}`; ascent program for an airless body; stand `phase: ascent` | about $60k | under 1 | No |
| 10. Return | same craft, 3.4 km/s | `launch_transit` with `tof_hours`, `entry_fpa_deg` | none | 380 (tick 9020 to 9400) | No |
| 11. Reenter | heatshield and parachutes, 15.6 t at entry | `atmospheric_reentry` program; stand with `entry_speed_ms` about 13,600 | $2,000 per stand run | under 1 | No. `reentry_capsule_v1.py` ran in our twin only, at low-orbit speed. Parachutes alone land 14.0 t at most |
| 12. Sell | none | `spot_trade` `{node_id: "earth_tanegashima", commodity: "pgms", delta_tonnes: -10}` | none | 1 | No. PGMs have never appeared on any book we recorded |

## 1. Where the metal is

**The rule.** Recipe `carbonyl_pgm_refining` has `requires_pgm_deposit: true` and is named "Mond Carbonyl Siderophile Refining (Metallic Asteroid Fe-Ni-PGM Only)". Recipe `refine_rare_earths` is named "... PGMs require Metallic Asteroids" (catalog `recipes[]`). No other recipe outputs `pgms`. PGMs cannot be bought on Earth: `spot_trade` sells only "physically returned provenance-backed" exports (manual line 358).

**Which bodies.** Deposits start "unrevealed under strict Fog of War" (manual line 3) and the catalog carries "zero deposits, zero quirks" (manual line 83). Only names hint:

- `belt_psyche`, "16 Psyche (Metallic Core)". The catalog asset `asset:psyche_probe` "scouts 16 Psyche PGM core" and is tied to the tender `psyche_pgm_return` (10 t of `pgms` to Earth, $1.25M, delivery by tick 10000). Bidding closed at tick 1400 with no bids, so it pays nothing now (live `/v1/rfps`).
- `nea_1986da`, "6178 1986 DA (Metallic NEA)". The thorium tender is titled "1986 DA & Trojan Actinide-Thorium Earth Reentry".
- Every other body (Moon, Mars, the six other near-Earth asteroids, Ceres, Vesta, Pallas, the Trojans, the Jovian moons): no source says PGMs are there, and the recipe name says they are not **[I]**. Site telemetry exposes `dep_pgms` on every site (manual line 410), so the server can store a PGM grade anywhere; only a survey would tell.

**What is known.** Nothing.

- DB `assay_discoveries`: 408 rows, every one an Earth node at survey level 2 with `revealed_deposits_json = {}`. `geoscans` and `geoscan_cells`: 0 rows. `events`: no row mentions a deposit, assay or asteroid.
- Public: no listing or broadcast offers an asteroid survey. One team asked for Ryugu PGM surveys at tick 3106 ("inquiry only"). No `pgms` order has ever been on a book we recorded (DB `book_top`).
- The `rare_metals` sector has had sales: world supply peaked at 6.5 t per tick at ticks 5844 and 6034 (DB `macro_snapshots`). Ad Astra (co-36897) sells lunar `thorium_isotopes` at $60,000/t (45 t) and `refined_rare` at $40,000/t (22 t) on the `llo_depot` book, so those sales were lunar thorium or rare earths, not PGMs **[I]**. Supply is 0.0 now.

**How a deposit is revealed.**

1. Be there with a powered `sensor_suite`. Survey level advances one step per 6 ticks (`processes.physics.prospect_ticks_per_level`), and each step sends an `assay_discovery` packet with "newly revealed deposits and quirks" during a high-gain pass (manual line 77; DB column `direct_survey`).
2. `scan_surface_swathe` `{assembly_id, body_id, center_lat_deg, center_lon_deg, radius_deg}`: "Maps a 5x5 2D surface prospecting grid (ore grades, terrain slope, boulder hazard) using a powered `sensor_suite`" (schema). Cells arrive as `recon_geoscan` packets and are kept only 32 ticks (manual line 15).
3. Buy another team's survey (`survey_intel` listing). None exists for an asteroid.

**Nearest candidates.** My own Lambert scan from the catalog's orbital elements (they reproduce the catalog's positions at four ticks). Delta-v is after low orbit: Oberth burn from 400 km plus rendezvous, then departure from the body; Earth arrival is a direct reentry. Departure no earlier than tick 7700, 40 ticks on site, back by tick 10060.

| Body | PGM hint | Distance now | Cheapest round trip back by 10060 | Leave LEO, arrive, leave, Earth (ticks) | One-way arrival, cheapest |
|---|---|---|---|---|---|
| `nea_1986da` | yes | 4.3 AU from the Sun, near its far point | **19.7 km/s** (16.3 out, 3.4 back) | 7700, 8980, 9020, 9400 | 8.0 km/s, arrives 9700 |
| `belt_psyche` | yes | 3.1 AU from the Sun | **25.9 km/s** (15.8 out, 10.1 back) | 8060, 9060, 9100, 10060 | 11.9 km/s, arrives 9500 |
| `nea_kamooalewa` | none | 0.5 AU from Earth | 7.1 km/s (5.8 out, 1.3 back) | 8500, 9120, 9160, 10060 | 6.0 km/s, arrives 9080 |
| `nea_ryugu` | none | 1.4 AU from Earth | 8.5 km/s (5.1 out, 3.4 back) | 8020, 8840, 8880, 9500 | 5.0 km/s, arrives 8880 |
| Moon (`llo_depot`) | none | 0.003 AU | 4.7 km/s (3.1 + 0.8 out, 0.8 back) | 14 ticks each way | 3.9 km/s |

Nearest by delta-v and by ticks among the bodies with a PGM hint: **1986 DA**. Nearest body of any kind: the Moon, which has no PGM hint.

## 2. The chain, action by action

All fields are from the schema unless a manual line is given. Every off-Earth mining, refining or fabrication assembly must have a site program bound (manual line 388). Off-Earth commands wait for a ground pass and the round-trip light time (manual lines 374 and 378): at 3 AU that is one tick.

1. **Build on Earth.** `register_blueprint` `{name, frame, modules}` for the mine and for the return craft; `build_assembly` `{blueprint_id, node_id: "earth_tanegashima", packed: true, label}`. Cash builds are allowed "only at Earth spaceports" (manual line 198). Every module in the table is Earth-buildable. `vacuum_only` is forced only by `frame_shipyard`, a nuclear or electric stage or module, cargo capacity over 80 t, solar area over 300 m² or radiator area over 220 m² (manual line 329). So `nuclear_core`, `ntp_thruster` and `ion_thruster` cannot be built at our pad, and the mine must run on solar arrays at 5% to 11% of Earth sunlight (catalog `solar_flux` at tick 7432: 0.107 at Psyche, 0.053 at 1986 DA).
2. **Launch.** `launch_transit` `{assembly_id, destination_node, launch_azimuth_deg, kits, cargo}`. Proven with 13.5 t. Earth launches "must insert into low parking orbit first" (manual line 312).
3. **Assemble and fuel.** `dock_assemblies` `{primary_assembly_id, secondary_assembly_id}` runs the docking flight phase and needs a bound `orbital_docking` program (manual line 275). `transfer_propellant` `{from_assembly_id, to_assembly_id, lox_tonnes, lh2_tonnes}`; `refuel_assembly` `{assembly_id, from_assembly_id}`; `buy_depot_fuel` `{spacecraft_id, depot_assembly_id, propellant, max_unit_price}`. Stand: `phase: orbital_docking`, $2,000.
4. **Leave low orbit.** `launch_transit` `{assembly_id, destination_node: "nea_1986da", tof_hours, transfer_mode}`. `tof_hours` is required for orbital legs and the server computes the ejection and capture burns from it (`/tmp/srdocs/PHYSICS_SPEC.md` line 64). The burn is paid from the craft's own tanks by the rocket equation (manual line 313). LH2 boils off at 0.22% per tick (catalog `economy.company.lh2_boiloff_per_tick`): over a 1,280-tick cruise 94% is lost unless a cryocooler runs the whole way (manual line 340).
5. **Land.** `launch_transit` with `target_body`, `target_lat_deg`, `target_lon_deg` (land-anywhere targeting, manual line 186) and a program bound with `bind_flight_software` `{assembly_id, phase: "powered_descent", program_id}`. On 1986 DA touchdown must be under `clamp(0.45 × v_esc, 1.2, 4.5)` m/s with `anchor_grapple: True` below 40 m (manual lines 274 and 295). On Psyche (0.124 m/s²) the limit is 7.5 m/s. Stand: `phase: powered_descent`, `body_node_id: "nea_1986da"` or `"site:{body}:{lat}:{lon}"` (manual line 119), $2,000.
6. **Deploy the mine.** `deploy_kit` `{kit_id}`, `bind_site_autonomy`, then `set_policy` `{assembly_id, enabled, duty_cycle, recipe: "carbonyl_pgm_refining", extract_target}`. Mine kit, 21.1 t, import $215k, about $194k at Tanegashima's 0.9 multiplier **[I]**: `frame_static` (4.0 t, 12 slots), 2 `extractor` (2.5 t, 28 kW each), `processor` (3.2 t, 64 kW), `sensor_suite` (0.8 t), `radiator` (1.0 t), `battery_bank` (2.0 t), 6 `solar_array` (0.85 t each). It draws about 156 kW; six arrays give about 77 kW at Psyche today, so it runs at about half duty. Autonomy stand: $750, scenario `silica_glaze` (the drill fault).
7. **Extract.** Each `extractor` digs 2.4 t per tick (`extraction_rate_t`). The recipe needs both `regolith` and `rare_earths`, hence two extractors **[I]**.
8. **Refine.** 0.28 t of `pgms` per run; a new recipe starts at 0.38 of rate and gains 0.155 per tick (catalog `processes.physics`). Ten tonnes takes about 40 ticks at full power and about 80 at half duty. Mining is not the slow part.
9. **Load and lift off.** `launch_transit` `{assembly_id, destination_node, cargo: {"pgms": 10}, tof_hours}` with a program bound for `ascent`. The server flies no default program (manual line 137).
10. **Return.** One burn of 3.4 km/s from 1986 DA; `entry_fpa_deg` sets the entry angle.
11. **Reenter.** Vehicle with `heatshield` (module, 1.2 t) or `design_parametric_vehicle` with `heatshield: {diameter_m, ablator_mass_t, lift_to_drag, has_chutes}`. Entry is about 13.6 km/s from 1986 DA and about 20 km/s from Psyche. Radiative heating starts above 9.5 km/s and grows with the fifth power of speed (manual line 269). Peak load must stay under 14.5 g and parachutes alone land at most 14.0 t (manual line 273). Stand: `phase: atmospheric_reentry`, `entry_speed_ms`, `entry_fpa_deg`, $2,000. **[U]** whether an orbit-to-Earth `launch_transit` may name `earth_tanegashima`.
12. **Sell.** `spot_trade` `{node_id: "earth_tanegashima", commodity: "pgms", delta_tonnes: -10}`. Cash arrives at the next tick boundary.

## 3. The vehicle

**What we can put in low orbit.** Starter Lifter Mk-I: 13.5 t per flight, booster recovered, $216k a flight (rebuild $112k, fuel $104k). Its upper stage (9.99 t dry, 463.8 s) arrives with 6.5 to 8.4 t of hydrolox after a 12 to 13.5 t load (DB `flights.propellant_remaining_t`, seven flights). That is about **1.3 km/s** with the load still aboard and 2.3 km/s empty. One light flight at tick 1367 arrived with 18.2 t, about 4.7 km/s empty **[I]**.

**What the mission needs, 1986 DA, 10 t of PGMs.**

| Leg | Delta-v | Mass at start of leg |
|---|---|---|
| Return craft leaves the asteroid (5.6 t dry + 10 t cargo) | 3.4 km/s at 450 s | 33.5 t |
| Arrival at the asteroid (return craft + 21.1 t mine) | | 54.6 t |
| Leave low orbit, three hydrolox stages at 473 s, tanks 7.5% of propellant (manual lines 325 and 329) | 16.3 km/s | **about 3,200 t** |

- 3,200 t is 237 Starter flights, about $51M, and about 3,300 ticks of launches at our proven rate. A 1 t sample return still needs about 2,100 t.
- Psyche needs 15.8 km/s out and 10.1 km/s back: several times more again.
- A custom `design_parametric_vehicle` is capped at 650 t of propellant in stage 1, 320 t in each later stage, and 80 t of cargo before it is forced `vacuum_only` (schema `types.StageSpec`; manual line 329). So at most 80 t per Earth launch: 40 launches of a lifter that has never been designed, priced or flown. Our `lifter32` design (30 t in the twin) has never been registered on the live server (research 22).
- **Refuelling in orbit does not close the gap.** The only propellant for sale off Earth is 1.2 t of LH2 at $6,200/t on the `leo_return` book. All game, 49 t of LOX and 4.4 t of LH2 have traded there (DB `book_top`, `trades`). The only depot tariff ever published (Fiberglass, LH2 $6,200/t, LOX $1,800/t) was last seen at tick 4862. Nothing is sold at `llo_depot` or beyond.
- Electric and nuclear stages would cut the mass, but both are `vacuum_only` and their build needs an orbital shipyard plus `pgms` or `thorium_isotopes` and `zero_g_semiconductors` (manual lines 326 and 327). We have none of these.

**If a near-Earth asteroid held PGMs** (no evidence): Kamo'oalewa or Ryugu need 7.1 to 8.5 km/s and about 180 to 195 t in low orbit. That is 14 to 15 Starter flights, about $3.1M of launches plus about $0.3M of hardware, against $1.58M of credit. The return would land between tick 9500 and tick 10060.

## 4. Cost, time and the money

- **Revenue.** 10 t sold at tick 9400 with `Q_cap` about 425 t: `P = 105,000 / (1 + 0.65 × Q / Q_cap)` integrated (manual lines 353 to 358) gives **$1.04M**. If the catalog's unexplained `orbital_earth_return_discount: 0.18` is a haircut, $0.85M **[U]**.
- **Cash.** About $51M of launches for $1.04M of metal. We have $7k cash, $924k of debt and $1.58M of unused credit (2% fee, 0.015% per tick; manual line 201).
- **Earliest sale if we started now with everything working:** tick 9400, and only on the 19.7 km/s trajectory that no vehicle we can build can fly. On any budget up to 16 km/s there is no trajectory that returns before tick 10080.
- **Latest start that still settles before 10080:** already gone.

| Delta-v after low orbit | Latest LEO departure, 1986 DA | Latest LEO departure, Psyche |
|---|---|---|
| 10 km/s | tick 5360 | none |
| 12 km/s | tick 6440 | none |
| 16 km/s | tick 7580 | tick 6920 |

The cheapest 1986 DA round trip of the whole game was 9.45 km/s, leaving low orbit at tick 5360. The cheapest for Psyche was 14.9 km/s, leaving at tick 4220.

## 5. What already exists in the team code

On the VM in `/root/swarm-hackathon/team-sample/`:

| Item | Covers | State |
|---|---|---|
| `flight_sw/lunar_descent_v1.py` | `powered_descent`, with slope divert and `anchor_grapple` on low-gravity bodies | Lands in our twin on the Moon only (`tests/test_sim.py` line 60). Never uploaded, never on the stand |
| `flight_sw/reentry_capsule_v1.py` | `atmospheric_reentry` | Lands in our twin from low-orbit speed (research 19). Never uploaded, never on the stand |
| `flight_sw/docking_vbar_v1.py` | `orbital_docking` | Docks in our twin (`tests/test_sim.py` line 61). Never uploaded, never on the stand |
| `astro/lambert.py`, `astro/porkchop.py` | `tof_hours` for Earth to Moon and Earth to Mars | Works locally. No asteroid case. Never checked against a real transit |
| `controller/plans.py` | accepts all 48 action kinds, so a human-approved plan can send any step above | Works. It was used today |
| `controller/missions.py`, `controller/policy.py` | Earth to low orbit only | `policy.py` line 491: "MEO/GEO need an orbital transfer (tof_hours) we do not fly" |
| `site_sw/` | power, thermal, fault handling, zero-g recipe | No program sets `extract_target` or a mining recipe |
| Blueprints | Starter, satellite kits | No lander, no capsule, no mine |

Research 22 reached the same result for a beam satellite: no vehicle, program or controller path beyond low orbit.

## 6. Odds and the cheapest proof

**Probability of a PGM sale before tick 10080: under 0.1%.** The trajectory arithmetic alone rules it out. No software or money fixes it.

Cheapest steps that prove or kill it:

1. **Already done, $0:** the trajectory scan above. It kills the plan.
2. **$0:** read `/v1/rfps`, `/v1/p2p/listings` and the public books for any PGM survey or PGM for sale. Done at tick 7432: none.
3. **$2,000:** one stand run, `phase: powered_descent`, `body_node_id: "nea_1986da"`, with `lunar_descent_v1.py` and a small lander from `design_parametric_vehicle` (designing is free **[I]**). It proves or kills the landing program on the PGM body. It does not change the verdict.

## 7. What can be reached and shown today

About 2,440 ticks remain, 100 minutes of real time.

| Milestone | What it shows | Cost | Ticks | Odds today |
|---|---|---|---|---|
| A. Lander qualified on the stand at 1986 DA or Psyche | our descent program lands on the PGM body in the official simulator | $2,000 per run, 2 to 3 runs; fits in the $7k cash | 10 to 30 | about 60% |
| B. A craft out of low orbit | first beyond-LEO transit: fly a Starter with no payload, then `launch_transit` the upper stage to `llo_depot` (3.9 km/s of the 4.7 km/s it would have **[I]**) | about $216k of credit plus the 2% fee | about 15 to launch, 14 in transit | about 35%; earns nothing |
| C. A deposit scanned | a self-propelled scout (`frame_orbital` + `thruster` + `sensor_suite` + `solar_array`, 6.05 t) to `llo_depot`, then `scan_surface_swathe` of the Moon. It reveals lunar deposits, not PGMs | about $295k of credit | about 35 | about 20% |
| D. A `rare_metals` sale that is not PGMs | capsule tug to `llo_depot`, buy 5 t of Ad Astra's thorium at $60,000/t, return, reenter, sell at $92,000/t | about $595k of credit; revenue $460k; **loses about $135k** | about 60 | about 5% |
| E. A PGM deposit scanned, or PGMs mined | | | not before tick 8880 even one-way | 0% |

A is the only one that costs less than the cash on hand. B, C and D add debt and lower NEV; D depends on four unverified server behaviours (the orbital leg, buying at a hub with no assembly there, the Earth destination of a return transit, and provenance on bought goods).

## Not verified

- That PGM deposits exist at Psyche or 1986 DA at all: the names say so, no survey does.
- Every delta-v here is from my own patched-conic Lambert scan with 20-tick steps, not from the server. The server's burn for a given `tof_hours` may differ, and `transfer_mode` is undocumented.
- That an orbital `launch_transit` needs no flight program, and how it treats plane changes.
- Kit and vehicle build prices (0.9 × import is carried over from research 16).
- The light-flight figure of 4.7 km/s for an empty Starter upper stage (one flight, tick 1367).
- `orbital_earth_return_discount: 0.18`.

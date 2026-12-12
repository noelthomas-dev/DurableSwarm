# 06: Do our site programs survive all seven hazards?

Research for ticket [06](../issues/06-site-programs-vs-seven-hazards.md). Read-only, $0 spent. Data read between ticks 2359 and 2573 (20:38 to 20:47 UTC, Dec 12 2026). "MC" is mission-control's read-only SQL (`POST /api/sql`); "CDB" is the controller's `/data/controller.db` opened read-only. "IK" is the teammate knowledge dump published at 20:45 UTC (`/root/DurableSwarm/insight-knowledge/` on the VM, copy at `/tmp/insight-knowledge/` on this Mac). Anything marked **inference** was not observed directly.

## Answers

**1. Which programs are bound to which assemblies, and what is their health now?**
Nothing is bound to anything, because we have no off-Earth assemblies left. All 13 (6 compute buses and 7 spent upper stages, all at `leo_return`) were wrecked and then shattered between ticks 1477 and 1730. `assembly_count` has been 0 since tick 1730 and was still 0 at tick 2492; the state snapshot at tick 1966 has `assemblies: {}`, `infrastructure_value: 0`, `fleet_value: 0`. The $26,927 of off-Earth assets in `whoami` is salvage stock at `leo_return`, not infrastructure.
Four site programs are still stored on the server: `site-8e97aaf2` (edge-37789, v1), `site-v2-a30770bf` (edge-37921), `site-v3-4decfe5f` (edge-37960), `site-safe-200638` (edge-38022). The upper stages never had a program. The controller would bind v1 again today (see "What would be bound next").

**2. Does the bound program respond to each hazard as the cookbook and VM spec require?**
On paper v1 follows the cookbook template for all seven hazards almost line for line. On the real server that was not enough. It has a wrong response to `high_heat`, a partial one to `kessler_debris`, and its `cme_storm` response became fatal once v3's duty cap was added on top. The other four hazards never occurred on our assets. The full table is below.

**3. Has each program passed a twin run or a stand run for each hazard?**
Every program passes all seven stand-named scenarios in both local twins, including the v1 that lost the fleet, so those seven twin scenarios tell us nothing about survival. They do not model a coolant leak, the real bus's power and heat numbers, or real debris risk. A teammate added a local-only `coolant_leak` replay to the twin at 20:38 UTC; it is the one scenario that separates the programs: v1, v2, v3 and site-safe fail it, v4 passes. Only `site_fdir_v4` has real stand runs: 3 of 7 scenarios (`high_heat`, `kessler_debris`, `orbital_conjunction`), all survived at health 1.0. The v4 file on disk differs from the bytes that ran on the stand. No program that actually flew was ever run on the stand. The controller has no site-qualification step.

**What staged v4 still lacks** (detail in "Staged v4: what is covered and what is not"):
- No response in code: `cryo_boiloff`, `silica_glaze`, and the slow health wear.
- Response in code but no real-server evidence: `lunar_night`, `cme_storm`, and the coolant leak at live leak rates.
- Stand evidence exists but for different bytes: `high_heat`, `kessler_debris`, `orbital_conjunction`.

**4. Which faults hit us, and did the response work?**
- Coolant Loop-A leak on all 13 assemblies within 4 to 20 ticks of arrival. v1 has no response. This was the main cause of loss.
- Thermal overheating on all 6 buses (194 `thermal_bus` warnings) and thermal runaway above 395 K on 12 of 13 assemblies (11 server events, plus bus 2, which went from 306 K to 410 K and health 0.04 in one tick with no event logged). Bus 3 is the exception: it peaked at 394.6 K and reached the 0.05 wreck line through the slow wear. v1's duty shed did not hold the bus below 345 K.
- Cryo ullage overpressure and uncorrected memory errors on all 7 upper stages. No program was bound, so no response.
- Debris: 6 strikes on upper stages, 13 collisions that shattered wrecks. All 8 conjunctions on programmed buses were evaded with 0% damage, so that reflex worked.
- A slow health loss on every bus that grew from 0.1% to 1.7% per tick. No program has a response. The cause is not in the docs (**inference**: debris wear).

## The seven hazards against the bound program

"Bound program" is v1, `site-8e97aaf2`: the only program the controller binds, and the one the fleet flew on for its first 45 to 124 ticks. Source: `/app/site_sw/site_fdir_v1.py` inside the `team-controller` container (md5 `2ed93a79…`, 4,487 bytes, matches `source_bytes` of edge-37789 in state snapshot 7).

"Staged v4" is `team-sample/site_sw/site_fdir_v4.py` (md5 `72f897c0…`, 4,058 bytes), never uploaded to the server. IK README section 4 lists it as "staged for the next attempt (not flown)".

| Hazard | What cookbook / spec require | Flown v1: response in code | Staged v4: response in code | Test evidence (v1 / v4) | Seen live | Outcome live (v1 and its patches) |
|---|---|---|---|---|---|---|
| `lunar_night` | Shed load on low battery; heater below 248 K with loops stowed; never below 218 K | **Correct on paper.** Budgets the battery to keep 30% at dawn, heater below 250 K, loops stowed | **Correct on paper.** Same budget, heater below 248 K, loop code 0 | v1: twin survived 1.00. v4: twin survived 0.99. No stand run for either | No. `leo_return` is `continuous_orbital`; we had no surface asset | Untested on the real server |
| `cme_storm` | `sel_latched` → `avionics_power_cycle` + duty 0, first; `edac_scrub` when SEU count > 0; shed to 0.15 on flare or CME within 2 ticks | **Correct, same as the template.** Gap shared with the template: the latch path returns before evade and keeps `coolant_loop: "dual"` | **Correct, and better.** Scrubs on SEU or flare; latch path keeps evade and the chosen loop; duty can only rise 0.12 per tick, so it cannot jump to 1.0 when a shed ends | v1: twin survived 1.00. v4: twin survived 0.99. No stand run for either | Probably. Server "degraded" events report `duty=0.15` on buses 1, 2, 4 at ticks 1562 to 1576, which v3 only commands in the flare/CME branch (**inference**). No SEU anomaly ever fired on a programmed bus | Shed worked. The release killed three buses under v3 (see cause 4) |
| `cryo_boiloff` | Cryocooler when ullage > 225 kPa, only with battery > 0.30 and bus < 340 K; relief vents at 285 kPa | **Wrong for an upper stage.** Commands 8 to 95 kW of cooler (95 kW at 315 kPa). Live `/SKILL.md` section 4.3 says more than about 9 kW on a spent stage drives it past 395 K. Also runs the cooler at 340 K and hotter, where the template turns it off | **None.** `cryocooler_kw` is always 0 and it never vents | v1: twin survived 0.92. v4: twin survived 0.90; in the real `kessler_debris` stand run the `cryo_ullage` anomaly fired on 71 of 72 ticks unanswered, 1.53 t boiled off, health stayed 1.0 | Yes, on all 7 upper stages (315 kPa, 1 to 2 ticks after arrival). Buses carry no propellant | No program was bound to the stages, so nothing responded |
| `silica_glaze` | Dust sweep when coat > 0.12; bakeout and reverse drill when glaze > 0.8, with battery > 0.5 | **Correct, same as the template** | **None.** No dust sweep, bakeout or drill command | v1: twin survived 1.00. v4: twin survived 0.99, only because glaze and dust cost no health in the twin. No stand run for either | No. We have no drill or surface asset | Untested on the real server |
| `high_heat` | Hold 245 to 335 K; duty ≤ 0.45 above 332 K, 0 at 360 K; runaway above 395 K costs 28% health per tick | **Wrong for the real bus.** Sheds on the temperature at the start of the tick, but the bus reaches equilibrium inside one 8.64 h tick, so it alternates duty 1 / duty 0 | **Plausible.** Duty tapers 306 → 320 K on temperature plus twice its rise, falls with `heat_gen_kw / heat_reject_kw`, 0 at 320 K, capped at 0.7 | v1: twin survived 1.00 with a final temperature of 380 K (the twin only punishes > 395 K); no stand run. v4: real stand survived at health 1.0, but duty was 0.0 on all 72 ticks, and the run predates the 0.7 cap | Yes, on all 6 buses | Failed. Buses 1 to 4 alternated 269 K / 356 to 385 K for 100+ ticks; 225 bus-ticks at ≥ 345 K across the fleet |
| `kessler_debris` | `evade_conjunction` when `collision_risk_pct > 1.2` | **Partly correct.** Evades above 1.2. Nothing for the slow wear | **Partly correct.** Evades above 0.8 or on `in_conjunction`. Nothing for the slow wear | v1: twin survived 1.00 (twin risk is 0.3 or 2.5; the real stand shows 25 to 38). v4: real stand survived at health 1.0, 14 conjunctions avoided, pre-cap bytes | Yes | Evade worked 8 of 8 times on programmed buses. The debris came from our own 13 wrecks (143.6 t) |
| `orbital_conjunction` | Same reflex | **Correct for risk > 1.2.** Ignores the `in_conjunction` flag | **Correct** | v1: twin survived 1.00. v4: real stand survived; the trace is identical to its `kessler_debris` trace | Yes (same events as above) | Worked |
| Coolant Loop-A leak (not one of the seven; the server reports it as anomaly `coolant_loop`) | Server text: "switch coolant_loop=2 to isolate onto Loop-B". Not in the cookbook or the VM spec | **None.** Always commands `dual` | **Yes.** Drops a loop below 90 kPa or falling 6 kPa or more per tick; caps duty at 0.55 on one loop | Twin `coolant_leak` replay (added 20:38 UTC, per-loop radiator share is assumed): v1 degraded, 43 ticks above 335 K; v4 survived, 0 ticks above 335 K. v4's real `high_heat` stand trace includes a leak (218 → 130 kPa) and ends isolated on Loop-B | Yes, on all 13 assemblies | The main cause of loss. v2 isolated it from tick 1506 and the anomaly stopped |

Latching (VM spec section 1): v1 reads every key with `telem.get(k, default)`, so a missing key cannot raise. A key that is present with value `None` does raise (`TypeError` → `VmError` → actuators latched at full draw) in v1, v2, v3 and site-safe; v4 and `lifter_safe_v1` guard against it. Whether the real server ever sends `None` is unknown. Source: `/tmp/research-06/probe.py` run on this Mac against the teammates' strict executor (`.local/manual/ts-realvm/sim/vm_exec.py`).

### Staged v4: what is covered and what is not

| Item | Response in v4 | Evidence | Gap |
|---|---|---|---|
| `lunar_night` | Yes | Twins only (assumed rig) | No stand run. Never flown. Not needed while we stay in LEO |
| `cme_storm` | Yes | Twins only | No stand run. This is the hazard whose release killed three buses under v3; v4's 0.12 per tick slew is the fix and has only been exercised in my local probe (after a 20-tick flare on one loop: 0.15, 0.27, 0.39, 0.51, then held at 0.55) |
| `cryo_boiloff` | **No** | Real stand: anomaly unanswered for 71 ticks, no health loss in 72 ticks | Acceptable for a bus with no tanks. Not usable on an upper stage, a depot or a tanker |
| `silica_glaze` | **No** | Twins pass because the twin does not charge health for glaze | Not usable on any drill or surface asset |
| `high_heat` | Yes | Real stand, survived, pre-cap bytes | In that run it earned nothing (duty 0 for 72 ticks). No stand run of the current file |
| `kessler_debris` | Evade only | Real stand, survived, pre-cap bytes | Nothing for the slow wear; no stand run of the current file |
| `orbital_conjunction` | Yes | Real stand, survived, pre-cap bytes | No stand run of the current file |
| Coolant leak | Yes | Twin replay; one real stand trace with a stepwise leak | Never flown. In the stand trace `coolant_loop` flipped 3 / 2 on alternate ticks while Loop-A sat between 152 and 218 kPa (it only fell every second tick there). At live rates of 16 to 32 kPa every tick my probe shows it holding Loop-B |
| Slow health wear | **No** (`auto_repair` with 8 kW below 0.92 health needs co-located parts) | None | IK README open question 1: untested whether it is debris wear |
| `None` telemetry values | Guarded (`rd()` helper) | Local probe | None |

Things that apply to every row: v4 has never been uploaded (the server holds four programs, none of them v4); the file on disk has two lines the stand never ran; and the controller's config still names v1 (see "What would be bound next"). IK README section 4 pairs v4 with a different bus (1 compute_cluster, 4 radiators, 2 solar_array; simulated at 288 K nominal and 306 K with half the heat rejection lost, from `simulations/thermal/model.py`). v4 on the old 2-cluster, 2-radiator bus has no evidence at all beyond the twin replay.

`lifter_safe_v1.py`, the staged program for upper stages, has no stand run and no test, and nothing in the controller binds it. It commands no cryocooler, which live `/SKILL.md` section 4.3 says is the safe side for a stage, but it does not vent either, so `cryo_ullage` stays unanswered. The same section gives the two supported disposals: vent the residual propellant, or `scrap_assembly`.

### How the later programs differ

| Program | Flown | Change from v1 | Result live |
|---|---|---|---|
| `site-v2-a30770bf` (edge-37921) | All 6 buses, ticks 1506 to 1538 | Latches a leaking loop and runs the healthy one | Worked for the leak: peaks fell about 25 K (bus 1: 385 → 355 K) and the `coolant_loop` anomaly stopped after tick 1504. Still alternated hot and cold. Bus 4 hit 400 K at tick 1512 and lost 29% health |
| `site-v3-4decfe5f` (edge-37960) | All 6 buses, ticks 1538 to 1606 | Adds a duty cap that tracks the recent peak temperature | Worked for heat: buses sat at 269 to 311 K with full batteries for 40 ticks. **Bug:** the cap keeps climbing while another branch holds duty down, then releases at 1.0 (reproduced locally, see cause 4) |
| `site-safe-200638` (edge-38022) | Buses 2, 3, 5, 6 from tick 1606 | Is `team-sample/site_sw/site_fdir_v2.py` without its docstring: v1 plus loop isolation below 120 kPa. **No duty cap** | The three buses still alive ran away within 0 to 4 ticks (388 K, 412 K, 426 K) |
| `site_fdir_v4.py` (on disk only) | Never uploaded | Duty tapers 306 → 320 K with a rate lead, +0.12 per tick slew, 0.55 cap on one loop, 0.7 cap overall, evade above 0.8 or on `in_conjunction`, evade and loop kept on the latch path | Not flown. Has **no** cryocooler, dust sweep or bakeout, so no response to `cryo_boiloff` or `silica_glaze` (its header says it is for LEO compute buses) |
| `lifter_safe_v1.py` (on disk only) | Never uploaded | Duty 0, evade, scrub, power-cycle, loop isolation below 90 kPa, heater below 240 K | Not flown. No cryocooler, although `cryo_ullage` hit every stage. Nothing in the controller references it |

## Test evidence

| Evidence | Covers | Result | Source |
|---|---|---|---|
| `test_site_fdir_survives_all_surrogate_scenarios` | Host `site_sw/site_fdir_v1.py`, 7 scenarios, 72 ticks | Asserts "survived" | `team-sample/tests/test_sim.py:78` |
| Local twin, run for this ticket | v1, v2, v3, site-safe, v4, `lifter_safe_v1` × 7 scenarios | 42 of 42 survived; minimum health 0.90 to 1.00 | `team-sample/sim/site_twin.py`, run on this Mac (`/tmp/research-06/run_twin.py`) |
| ops-console twin, run for this ticket | Same six programs × 9 scenarios | 54 of 54 survived | `ops-console/onboard/twin.py` (`/tmp/research-06/run_oc.py`) |
| Teammate scripts for v2 and v3 | Regression against the ops-console twin, leak-isolation cases, a toy hot/cold bus | No saved output | `.local/manual/test_site_v2.py`, `test_site_v3.py` |
| `test_coolant_leak_replay_v1_fails_v4_survives` | Host v1 and v4 on the new `coolant_leak` scenario | Asserts v1 not survived, v4 survived with 0 overheat ticks | `team-sample/tests/test_sim.py:84` (file changed 20:38 UTC); decision recorded in `/root/DurableSwarm/Decision.md` |
| `coolant_leak` replay, run for this ticket | All six programs, 72 ticks | v1, v2, v3, site-safe: degraded, 43 to 44 ticks above 335 K. v4 and `lifter_safe_v1`: survived, 0 ticks | Updated `team-sample/sim/site_twin.py` (md5 `37bcd473…`), run on this Mac |
| Real autonomy stand, `high_heat` | v4 before the 0.7 cap | Survived, health 1.0, `vm_fault: null`. Duty was 0.0 on all 72 ticks (bus pinned at 338 K, environment 385 K), so it earned nothing. `coolant_loop` flipped 3 / 2 on alternate ticks while Loop-A fell from 218 to 152 kPa | `.local/stand_high_heat_site_fdir_v4.py.json` |
| Real autonomy stand, `kessler_debris` | v4 before the 0.7 cap | Survived, health 1.0, 14 conjunctions avoided. `cryo_ullage` anomaly on 71 of 72 ticks with `cryocooler_kw` 0; 1.53 t boiled off | `.local/stand_kessler_debris_site_fdir_v4.py.json` |
| Real autonomy stand, `orbital_conjunction` | v4 before the 0.7 cap | Same as above; the per-tick trace is identical to the `kessler_debris` trace | `.local/stand_orbital_conjunction_site_fdir_v4.py.json` |

The real stand files in `.local/` are byte-identical to IK `stand_results/` (same md5s).

Why the seven twin scenarios pass everything:
- The rig is assumed and nothing like our bus: 60 kW solar, 2,400 kWh battery, 40 kW full-duty draw, 60 kW radiator (`site_twin.py:32-33`, marked ASSUMED at line 14). The real bus blueprint has 360 kW solar, 130 kWh battery, 367 kW draw and heat, 414 kW heat rejection (state snapshot 7, `blueprints/bp-37773`).
- Loop pressures were constant at 210 kPa (`site_twin.py:90` in the copy taken at 20:36 UTC), so no coolant leak ever happened. The 20:38 UTC edit adds the leak only to the local `coolant_leak` scenario; the seven stand-named scenarios are unchanged.
- Only temperatures above 395 K cost health; "survived" means minimum health ≥ 0.80 (`site_twin.py:172`).
- `team-sample/README.md:290` says it: "`site_twin` constants are ASSUMED. `site_fdir_v1` has not been run on the $750 autonomy stand."

Other gaps:
- **No site qualification in the controller.** `controller/qualify.py` only lints and sweeps flight scripts and calls the flight stand. `api.autonomy_stand` (`controller/api.py:105`) has no caller. CDB has no stand record for any site program (`kv` and `timeline` hold flight sweeps only).
- **The stand-run v4 is not the v4 on disk.** The stand files are dated 20:17 UTC and the trace reaches duty 1.0. `site_sw/site_fdir_v4.py` is dated 20:18 and adds `DUTY_CAP = 0.7` (diff against `/root/DurableSwarm/insight-knowledge/plan_and_patches/site/site_fdir_v4.py`: two lines).
- **`tools/lint_vm.py` passes a docstring that the real VM rejects.** The first v2 upload failed twice at ticks 1453 and 1454 with "site autonomy compile error: line 1: unterminated string literal" (MC `action_receipts`; CDB `plans` row `thermal-fix-v2-1`). The fix landed at tick 1506, 53 ticks later. Host `site_fdir_v1.py` and `site_fdir_v2.py` still start with a docstring and still lint clean.
- State snapshot 7 reports `sandbox_runs: 6`. **Inference:** 3 flight stand runs (`.local/manual/hitl_ascent_*`) plus these 3 autonomy runs.
- `/root/DurableSwarm/Decision.md` says v1 "passed all 7 surrogate and stand scenarios". I found no stand run of v1 anywhere (`.local/`, IK `stand_results/`, CDB), and `team-sample/README.md:290` says there was none. Read it as "the seven twin scenarios named after the stand's".

## Per-assembly health history

Sources: MC `assembly_vitals` (one row per assembly per tick, 2,321 rows from tick 1360), MC `events` (441 rows, ticks 1367 to 1730), MC `action_receipts`. Ticks are when the row was recorded. "Runaway" is the server's `CATASTROPHIC THERMAL RUNAWAY` event; "shattered" is its `KESSLER ORBITAL COLLISION … uncontrolled` event, after which the assembly leaves telemetry.

### Compute buses (frame_orbital, 2 compute_cluster, 3 solar_array, 2 radiator; $216,900 each)

| Bus | Deployed, v1 bound | Loop-A leak first reported | Health at v2 (1506) | at v3 (1540) | at 1581 | What ended it | Shattered |
|---|---|---|---|---|---|---|---|
| 1 `asm-37788` | 1382, 1383 | 1395 (17.7 kPa/tick, 0 kPa by 1406) | 0.69 | 0.57 | 0.30 | Tick 1582: 311 → 421 K in one tick, health 0.02. Runaway event | 1594 |
| 2 `asm-37809` | 1398, 1399 | 1402 (32.0 kPa/tick) | 0.73 | 0.61 | 0.33 | Tick 1582: 306 → 410 K, health 0.04 | 1685 |
| 3 `asm-37822` | 1414, 1415 | 1417 (26.2 kPa/tick) | 0.81 | 0.69 | 0.41 | Tick 1584: 395 K at duty 1.00, health 0.39. Then wear to 0.05 by 1605. Tick 1606 (site-safe bound): 388 K, health 0.04 | 1730 |
| 4 `asm-37836` | 1429, 1430 | 1433 (26.2 kPa/tick) | 0.86 | 0.51 | 0.23 | Tick 1512 (v2): 400 K, health 0.85 → 0.56. Tick 1584: 402 K, health 0.00. Runaway event | 1588 |
| 5 `asm-37851` | 1445, 1446 | 1458 (19.3 kPa/tick) | 0.93 | 0.87 | 0.60 | Tick 1586: 367 K. Tick 1608 (two ticks after site-safe): 412 K, health 0.00. Runaway event | 1618 |
| 6 `asm-37871` | 1461, 1462 | 1468 (16.4 kPa/tick) | 0.95 | 0.89 | 0.62 | Tick 1588: 366 K. Tick 1606 (site-safe bound): 382 K. Tick 1610: 426 K, health 0.00. Runaway event | 1621 |

Program changes on all buses: v2 at tick 1506, v3 at tick 1538, site-safe at tick 1606 (buses 2, 3, 5, 6 only). A manual `scrap_assembly` on bus 3 at ticks 1849 and 1850 failed with "unknown assembly"; it had already shattered.

Health loss per tick, from `assembly_vitals`:

| Bus | v1 (1470-1505) | v2 (1507-1537) | v3 (1541-1560) | v3 (1561-1581) | v3 (1590-1604) | Ticks at ≥ 345 K |
|---|---|---|---|---|---|---|
| 1 | 0.23% | 0.33% | 0.53% | 0.80% | wrecked | 70 |
| 2 | 0.26% | 0.37% | 0.53% | 0.85% | wrecked | 67 |
| 3 | 0.23% | 0.33% | 0.47% | 0.85% | 1.71% | 57 |
| 4 | 0.26% | 1.10% (includes the 400 K tick) | 0.53% | 0.85% | wrecked | 27 |
| 5 | 0.14% | 0.17% | 0.53% | 0.85% | 1.64% | 2 |
| 6 | 0.11% | 0.17% | 0.53% | 0.80% | 1.64% | 2 |

Buses 5 and 6 never overheated before tick 1540 and still lost health at the same rate as the others from then on.

### Spent upper stages (Starter Lifter Mk-I; no site program ever bound)

| Stage | Arrived | `cryo_ullage` | Loop-A leak | `avionics_seu` | Debris strikes (health after) | Runaway | Shattered (debris added) |
|---|---|---|---|---|---|---|---|
| `asm_starter_lifter_1` | 1368 | 1369 | 1389 | 1402 | 1426 (0.77), 1532 (0.49) | 1547 (399.4 K) | 1547 (13.6 t) |
| `asm-37768` relaunch-1 | 1381 | 1382 | 1386 | 1405 | none | 1477 (403.5 K) | 1490 (13.0 t) |
| `asm-37798` relaunch-2 | 1397 | 1398 | 1401 | 1417 | none | 1488 (403.2 K) | 1525 (13.9 t) |
| `asm-37815` relaunch-3 | 1413 | 1414 | 1418 | 1431 | 1422 (0.85) | 1499 (404.4 K) | 1575 (11.9 t) |
| `asm-37828` relaunch-4 | 1428 | 1429 | 1433 | 1445 | none | 1500 (403.6 K) | 1564 (12.3 t) |
| `asm-37842` relaunch-5 | 1444 | 1445 | 1451 | 1461 | 1446 (0.85), 1488 (0.68), 1521 (0.48) | 1548 (400.1 K) | 1584 (12.7 t) |
| `asm-37859` relaunch-6 | 1460 | 1461 | 1466 | 1479 | none | 1551 (405.2 K) | 1572 (12.9 t) |

Every stage followed the same path: ullage at 315 kPa on arrival, Loop-A leak, battery at 0 kWh within about 10 to 20 ticks, bus temperature climbing about 1 K per tick, runaway 95 to 180 ticks after arrival (three ticks at −28%), then a collision. The server's own strike text calls them "unautonomous/unpowered".

## The triggers, grouped by cause

MC `triggers`: 44 `assembly_fault` (ticks 1369 to 1607) and 416 `event_warning` (392 warning, 24 alert; ticks 1369 to 1730). The `assembly_fault` payload carries vitals only, no anomaly code; the code is in the matching `event_warning` message.

| Cause | Count | Where | Server's instruction |
|---|---|---|---|
| `thermal_bus` anomaly | 194 | 6 buses, ticks 1403 to 1607 | "engage active coolant_loop & throttle duty_cycle" |
| `coolant_loop` anomaly | 172 | 165 on buses (ticks 1395 to 1504), 7 on stages | "switch coolant_loop=2 to isolate onto Loop-B" |
| `cryo_ullage` anomaly | 7 | 7 stages | "raise cryocooler_kw for Carnot ZBO" |
| `avionics_seu` anomaly | 7 | 7 stages | "command edac_scrub in step_site before SEL trips" |
| Thermal runaway (alert) | 11 | 7 stages, buses 1, 4, 5, 6 | none |
| Kessler collision (alert) | 13 | all 13 assemblies | none |
| Hypervelocity debris strike | 6 | 3 stages | none |
| "Degraded below 40% health" | 6 | 6 buses, ticks 1562 to 1599 | none |
| `assembly_fault` | 44 | 13 first faults (one per assembly), then 31 repeats on buses | none |

Not triggers, but in MC `events`: 11 "Conjunction avoided … 0% damage" (8 on buses, 3 on stages).

## What killed the fleet

1. **The bus cannot run at full duty on one coolant loop.** Using the spec's radiator law with the blueprint numbers and a 265 K sink: two loops (414 kW) at full duty and the observed power ratio of 0.71 settle at about 322 K; live buses read 323 K before the leak. One loop (207 kW) settles at about 359 K; live buses read 356 to 365 K, rising to 385 K. Holding 335 K on one loop needs duty of about 0.47; holding 320 K needs about 0.34. Solar (360 kW, about 0.66 sunlit in LEO) is also below the 367 kW draw and the battery holds 130 kWh against a tick of 8.64 h, so full duty empties it every tick (87 `brownout_ticks` in the tick-1966 snapshot). Arithmetic is mine from `PHYSICS_SPEC.md` section 5 and snapshot 7; a teammate's fit reports the same law within 1 K (`/root/DurableSwarm/insight-knowledge/README.md`).
2. **Every assembly lost Loop-A and v1 kept commanding `dual`.** Bus 1 carried an unanswered `coolant_loop` anomaly from tick 1395 to 1504.
3. **v1's shed reacts one tick late.** Cold at the start of the tick → duty 1.0 → 365 K by the end → duty 0 → 269 K. Visible tick by tick in `assembly_vitals` from tick 1402.
4. **v3's cap wound up, then released.** v3 held 269 to 311 K from tick 1541 to 1581. The server reported `duty=0.15` at ticks 1562 to 1576 (v3's flare/CME branch) and then `duty=1.00, bus=394.6K` on bus 3 at tick 1584. Feeding v3 a flare for 20 ticks at 293 to 309 K reproduces it: cap climbs 0.40 → 1.00 while duty stays 0.15, then duty is 1.00 on the first tick after the flare. Buses 1, 2 and 4 went from 0.22 to 0.30 health to wrecks in that one tick; buses 3, 5 and 6 survived it at 366 to 395 K. That a flare was active is **inference** from the 0.15.
5. **The "save" re-bound a program with no cap.** `save-buses-200638` (approved by "captain", CDB `plans`) bound site-safe at tick 1606. Buses 3, 5 and 6 were at health 0.05, 0.24 and 0.28; all were wrecked by tick 1610. They were losing 1.7% per tick and would have wrecked within about 3 to 16 ticks anyway.
6. **The slow wear has no known cause.** It was the same on hot and cold buses, rose in step across all six, and no anomaly was flagged during it. It tracks the debris we added: 143.6 t from 13 collisions plus 15.5 t of strike shrapnel, starting at tick 1490. The real stand shows health flat at 1.0 for 72 ticks at 10 to 16 t of debris with evade on, so the link is not proven. **Inference**; the docs do not describe it. The teammate post-mortem reaches the same reading and lists it as an open question.
7. **The upper stages had no program and no disposal.** They produced 90.3 t of the debris and 6 of the 13 collisions before the first bus wrecked. Live `/SKILL.md` section 4.3 item 1 (copy at `/tmp/research-04/SKILL.md` on the VM) states the rule: "Spent upper stages remain live assemblies", with 15 kW of heat rejection against 4 kW of base heat, and "dead hulks raise node debris & collision risk for everyone".

IK README section 1 gives the same chain (leak within 5 to 15 ticks, load shed only after overheating, runaway above 395 K, wrecks shattered, stages with no program). Its debris figure for the stages is about 148 t; summing the 7 stage collisions in MC `events` gives 90.3 t, and all 13 collisions give 143.6 t.

Money, from MC `whoami`: off-Earth assets peaked at $1,634,316 at tick 1468 and were $26,927 from tick 1738 on. NEV fell from $2,761,263 (tick 1468) to $1,193,148 (tick 2491). Compute revenue stopped at $203,390 (tick 1623). The tick-1966 snapshot also shows `dsn_downlink_cost` of $183,470 and 142 `overheat_ticks`.

## What would be bound next

- `team-sample/config/match.toml:51` still says `site_script = "site_sw/site_fdir_v1.py"` and lines 50 and 56 still specify the 2-cluster, 2-radiator bus. The running container (image `46a951c2…`, started 20:00:29 UTC) holds only `site_fdir_v1.py`. `controller/missions.py:503-511` uploads and binds that file after every deploy. CDB `kv` has `site_program:site-8e97aaf2 = true`.
- Relaunch is off (`[relaunch] enabled = false`) and `policy:relaunch_count` is 6 of `max_missions = 6`, so nothing is flying now. Any re-enabled launch on this container binds the program that lost the fleet to the bus design that overheats.
- The fleet-health gate, automatic safe mode and spent-stage scrap exist only in host files dated 20:17 to 20:18 UTC. The running container has none of them (`grep -c fleet_watch /app/controller/policy.py` → 0; `scrap_spent_stage` → 0). A newer image was built at 20:19:11 UTC and is not running. I did not inspect its contents.
- No code path binds a program to an upper stage. The staged answer is `scrap_assembly` after deploy, which has never been tried on the real server on a live stage.

## Docs that disagree

- Local `FLIGHT_VM_SPEC.md` section 3 lists `coolant_loop` values but neither it nor the cookbook says a loop can leak or that the anomaly text names the fix. The live server sends that instruction in every `coolant_loop` event.
- The live `/SKILL.md` (v18.3) section 4.3 has the spent-upper-stage paragraph quoted above. The local `/tmp/srdocs/PHYSICS_SPEC.md` section 5 does not. The live text wins.
- The cookbook says its template "handles all seven HITL autonomy scenarios". The real stand's `high_heat` scenario includes a Loop-A leak (218 → 130 kPa in the v4 trace), which the template does not handle.
- The live `/docs/*` pages are a JavaScript app; a plain fetch returns only the shell, so I could not compare the live text with the local copies. The local copies were used throughout.

## Not verified

- The telemetry each program actually received (`flare_active`, `cme_eta_ticks`, `collision_risk_pct`, loop pressures). The stream carries only health, battery, fuel, power ratio, bus temperature and a fault flag per assembly.
- Why buses 5 and 6 ran cold (266 to 287 K) with power ratio 0.00 on alternate ticks under v1 and v2.
- Why an upper stage with 4 kW of heat and 15 kW of rejection climbs to 400 K with no program commanding a cryocooler. Live `/SKILL.md` section 4.3 explains the cryocooler route only.
- Whether heat rejection falls with health. The 410 to 426 K peaks at tick 1582 and later exceed the 382 K one-loop equilibrium, which would fit.

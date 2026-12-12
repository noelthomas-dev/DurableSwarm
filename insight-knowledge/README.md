# insight-knowledge: simulations, real-server findings and lessons (snapshot 2026-12-12 ~20:45 UTC, tick ~2300)

Everything our side learned before and during the match, for the team. No tokens, keys or passwords inside.
Tags: **REAL** = measured on the live match server. **MOCK** = our practice server (its numbers are invented).
**SIM** = model or simulation. **INFERRED** = reasoning from data, not directly observed.

## 1. What happened (REAL)
- 7 launches (flight 1 + 6 relaunches, ticks 1367-1458) from Tanegashima to `leo_return`: 7/7 reached orbit,
  7/7 boosters recovered. 6 compute buses deployed (frame_orbital + 2 compute_cluster + 3 solar_array + 2 radiator).
- All 6 buses and all 7 spent upper stages were destroyed by tick ~1730. Cash $3.9M -> $1.13M. Compute revenue $203k.
- Cause chain (post_mortem/): every asset got a "Coolant Loop-A" leak within 5-15 ticks of arrival; the onboard
  program kept both loops and full compute, shed load only after overheating (a bus can move ~100 K in one tick);
  thermal runaway (> 395 K) fried avionics; dead assets were then shattered in "KESSLER" collisions.
  Spent upper stages had no onboard program at all, overheated to 400+ K and added ~148 t of debris.
- Health loss on cool, fault-free buses rose with the debris we created (0.1-0.2%/tick at <= 42 t added,
  0.5% at 56 t, 0.7% at 106 t, 1.6% at 124 t). INFERRED cause: debris wear; not in the docs.
- Powered, programmed buses evaded every conjunction (10/10). Strikes only hit unpowered or dead assets.

## 2. Real-server facts that differ from the docs/practice server (REAL)
- 1 tick = 2.5 s (match ~7 h), not 1 s. `/v1/health` gives `tick_ms`.
- Catalog shapes: `spot_prices_by_hub[hub][commodity]` is a number; modules use `mass_t`, `import_cost`
  (build cost = import_cost x 1.25 markup x spaceport manufacturing mult), `heat_reject_kw`; orbital shells are in
  `nodes[]`; spaceports in `earth_spaceports[]`; no `blueprints` key. See `real_server_samples/` and
  `flight_controller/catalog_compat.py` in the flight-stack folder.
- `/v1/schema` actions are a list of `{kind, fields, required}`. All 15 action kinds our controller sends match.
- RFP rows: `id, kind, target_node, payout, bid_deadline_tick, deadline_tick, winners`. Kinds seen:
  sustained_power, comms_coverage, body_survey, commodity_delivery (to Earth). All had early bid deadlines (< tick 1400).
- Leaderboard rows are `{rank, score:{...}}`; rivals' cash and revenue fields read 0 (redacted).
- Module prices are low: compute_cluster $72k import, solar_array $15k, radiator $9k, frame_orbital $34k.
  A 12.3 t bus kit cost $216,900; fuel ~$148k per launch; starter rebuild with a recovered booster $107-129k
  (+~$4.3k per build).
- Thermal law fits telemetry within 1 K with T_sink = 265 K and capacity = sum of heat_reject_kw (simulations/thermal).
- The onboard program must not start with a docstring via the plan path (compile error "unterminated string literal").
- Data fees: `dsn_downlink_cost` reached $183k. It stopped after `set_peering_policy` with $0 ceilings (tick 1864).
  INFERRED: automatic relay/dish peering fees, not leaderboard reads.
- Autonomy test stand ($750/run) works and returns a per-tick trace: `stand_results/`.

## 3. Markets at tick ~2246 (REAL)
| Sector | Price | vs base | Saturation |
|---|---|---|---|
| orbital_compute | $373 / PFLOP-tick | 60% | 1.02 (supply 100; was 261 at tick 1500 when price hit $218) |
| beamed_energy | $454 / MWh | 95% | 0.09 |
| rare_metals | $105,000 / t | 100% | 0 supply all match |
| zero_g_manufacturing | $175,000 / t | 100% | 0 supply all match |
Field: 63 teams, 25 reached orbit, 9 hold > $100k off Earth, 39 idle at ~$4.16M, one team (Banjo) far ahead.
Listings: 54 software licences (7 sellers), 11 rideshares (4 sellers), power/shipyard/survey 1-2 sellers each.

## 4. What is staged for the next attempt (not flown)
- Probe bus: 1 compute_cluster + 4 radiator + 2 solar_array (11.1 t, ~$155k kit). SIM (calibrated): 288 K nominal,
  306 K with half the heat rejection lost.
- Onboard program `site_fdir_v4.py`: isolates a leaking loop, compute tapers 306 -> 320 K, capped at 70%,
  evades conjunctions, scrubs memory errors. REAL stand: 3/3 scenarios survived at health 1.0 (before the 70% cap).
- Controller: fleet-health gate (no relaunch until each bus survives 300 ticks cool, healthy, earning), scrap of the
  spent upper stage after deploy, automatic safe mode, one launch at a time. Unit-tested only.
- Gates: 50 ticks (no overheating, health >= 95%), 300 ticks (health >= 90%, revenue >= $120k). Cash floor $650k.

## 5. Folder map
| Folder | Contents |
|---|---|
| `real_server_samples/` | live `/v1/catalog`, `/v1/schema`, `/v1/rfps` responses |
| `simulations/` | thermal model, economics Monte Carlo (opening + match economics), RK4 twin sweeps at Tanegashima (750/750), 50-pad sweep, Lifter-32 tuning, `crowding.py` |
| `post_mortem/` | every event, receipt and telemetry row for ticks 1250-1715; three cold-rehearsal reports |
| `launch_forensics/` | who launched: ssh log, controller timeline, plans with uploaded program source, t0 log |
| `plan_and_patches/` | onboard programs v4 + lifter program, fleet-gate patch + tests, real-shape patch, emergency `safe_all.sh` |
| `stand_results/` | full real autonomy-stand responses for v4 (with per-tick trace) |
| `matchkit_docs/` | rules digest, competitive analysis, decision rules, unknowns, API cheat sheet, vehicles, economics |
| `playbook/` | overnight log (NIGHT_LOG.md), human playbook, current probe config |

The flight computer and controller code are in the sibling folder `flightCode/insight-flight-stack/`.

## 6. Open questions
1. Is debris wear the real cause of the slow health loss? (test: the probe's first 50 ticks at low debris: 7.7 t at tick ~2130)
2. Does `scrap_assembly` work on a spent upper stage in orbit, and does it stop the debris?
3. What does a beamed-energy bus actually earn per tick? (never flown by us)
4. Where does the leader's income come from? (their revenue fields are redacted; being checked)

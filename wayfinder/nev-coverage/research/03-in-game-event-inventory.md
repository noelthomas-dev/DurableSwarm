# 03: Every in-game event and who owns it today

Read between tick 2492 and tick 2540 (about 12:44 to 12:47 PM PST, Dec 12 2026). All reads were free and read-only.
The coverage matrix itself is in [`docs/coverage-matrix.md`](../../../docs/coverage-matrix.md). This file holds the answers and the evidence.

## Answers

**The list.** 68 in-game events in seven areas; the matrix has one row for each. Sources are listed under "Event sources" below.

**1. What signal detects each event today?**
- mission-control turns the stream and the free polls into trigger kinds. 18 kinds have fired at least once (table below).
- Four documented trigger kinds have never fired although their events did happen: `event_first_orbit`, `event_booster_recovered`, `event_arrived` (7 launch milestones and 7 arrivals happened) and `price_move`.
- No signal at all exists for: individual anomaly codes other than through the free-text event message, `sel_latched`, CME or flare warnings, collision risk before an impact, cryo ullage, comms-tier changes, queued commands that execute late, P2P order fills by rivals against us, credit interest, `submissions_locked`, and server HTTP 429/5xx.

**2. Who is the owner today?**
- The controller owns only launch missions (weather hold, receipt retry, flight result) and credit repayment. It has no active mission, and relaunch, RFP bidding, macro selling and quoting are all switched off in the live config.
- The bound site program is the owner of site hazards while a site exists. We have **no assemblies at all** since tick 1730, so today nothing is bound anywhere.
- agent-ops agents are named owners of failed receipts, flight results, warning events, assembly faults, RFP status changes, rank changes, rival NEV drops, public utilities, tariffs and comms mentions.
- A teammate is the real owner of everything that needed a response so far: all 9 plans the controller ran after the launches came from teammates' manual plans.
- Nobody owns: DMs, new RFPs (beyond a report), new listings, weather outside a mission, stream gaps and epoch resets (beyond re-ingest), server pause, P2P contracts, consortiums, order fills, and the tools-down lock.

**3. Does the owner respond or only report?**
- Only three things respond without a person: the bound site program (onboard), the controller's mission state machine, and the controller's credit repayment.
- Every agent only reports. agent-ops has `auto_approve = false` and `coordinator_may_approve = false`, so every card and plan waits at a human gate. All 40 cards are either expired (37) or still ranked (3); all 4 agent-ops plans expired; none was ever approved or handed to the controller.
- rfp-watch, weather-watch and ops-console are read-only by design and only report.

**4. How often has each fired?** Counts are in the matrix and in the tables below. The headline numbers, from mission-control at tick 2492:
- 441 `event` packets, all between tick 1367 and 1730: 380 `subsystem_fault`, 30 `impact`, 11 `thermal_runaway`, 6 `maintenance`, 7 `launch`, 7 `logistics`.
- 7 flights, all `ascent` / `success`. No flight failure has happened.
- 10 failed receipts, 3 stream epoch resets (each with an unrecoverable gap), 134 home weather changes, 1627 tariff changes, 337 rank changes, 36 rival NEV drops, 4 new RFPs, 1 DM (our own outbound message echoed back).
- Never fired: `command_queued`, `order_fill`, `recon_geoscan`, any beacon or blackout link tier, credit debt above zero, server pause, consortium, P2P contract, comms mention.

## What surprised me

1. **We own nothing off Earth.** The telemetry pulse at tick 2532 has `"assemblies": []`. The last row in `assembly_vitals` is tick 1729. All 13 assemblies (7 spent lifter stages and 6 compute buses) were lost between tick 1470 and 1730.
2. **The fleet-health code is on disk but not running.** `team-sample/controller/policy.py`, `missions.py` and `config.py` on the VM host were edited at 20:17 to 20:18 UTC and contain `fleet_watch`, `fleet_gate` and `scrap_spent_stage`. The running container was created at 20:00:19 UTC and its copies do not contain them (md5 differs; diff shows only those additions). The running controller never watched bus temperature or health.
3. **The live server does not serve the docs it advertises.** `$SPACERACE_API_URL/docs/protocol` returns a 2,729-byte HTML shell, and `/v1/openapi.json` returns 404 `not_found`. `/v1/schema` (version 18.3.0, `retention_window_ticks: 32`) has no enum for event categories, severities, anomaly codes, weather clearance, flight outcomes, or RFP and contract states. Those enums below come from observed data and are not a published contract.
4. **Real event names differ from the docs example.** The docs show `severity: "warning"`, `category: "thermal_runaway"`. The real server also uses severities `alert`, `milestone` and `info`, and categories `subsystem_fault`, `impact`, `maintenance`, `launch`, `logistics`.
5. **`tariff_change` is 56% of all triggers** (1627 of 2,881) and wakes `competitor_intel` (105 LLM calls, the most of any agent).
6. **The one site program the controller can bind does not handle the hazard that fired most.** `site_fdir_v1.py` never reads `loop_a_kpa` or `loop_b_kpa`; `coolant_loop` was 172 of the 380 anomalies.

## Event sources

### Stream packet kinds (PROTOCOL_ICD.md section 5)

The local copy `/tmp/srdocs/PROTOCOL_ICD.md` stops at section 5.3. Sections 5.4 to 5.9 are in the VM mirror `/root/swarm-hackathon/docs-mirror/txt/docs_protocol.txt` lines 271 to 420, and the live `/SKILL.md` line 77 lists the same nine kinds.

| Packet kind | Seen (mission-control `stream_packets`, tick 2492) | Tick range |
|---|---|---|
| `telemetry_pulse` | 2395 | 157 to 2492 |
| `event` | 441 | 1367 to 1730 |
| `assay_discovery` | 153 | 301 to 1951 |
| `action_receipt` | 123 (113 ok, 10 failed) | 1365 to 2216 |
| `flight_playback` | 7 | 1367 to 1459 |
| `dm_received` | 1 | 2138 |
| `command_queued` | 0 | none |
| `order_fill` | 0 | none |
| `recon_geoscan` | 0 | none |

Control frames without `seq`: `hello` and `stream_lagged` (PROTOCOL_ICD.md section 4.1). The controller's `control` table holds 4 `hello` and 1 `epoch_reset`, no `stream_lagged`.

Query: `select kind,count(*),min(tick),max(tick) from stream_packets group by kind`.

### `event` subtypes actually seen

Query: `select category,severity,count(*),min(tick),max(tick) from events group by category,severity`.

| Category | Severity | Count | Ticks | Message pattern |
|---|---|---|---|---|
| `subsystem_fault` | warning | 380 | 1369 to 1607 | `TELEMETRY ANOMALY [<code>] on <label> ...` |
| `impact` | alert | 13 | 1490 to 1730 | `KESSLER ORBITAL COLLISION at leo_return: uncontrolled ... shattered` |
| `impact` | warning | 6 | 1422 to 1532 | `Hypervelocity debris strike ... unautonomous/unpowered ... health 48%` |
| `impact` | info | 11 | 1405 to 1569 | `Conjunction avoided ... attitude dodge executed, 0% damage` |
| `thermal_runaway` | alert | 11 | 1477 to 1610 | `CATASTROPHIC THERMAL RUNAWAY ... (> 395K) — avionics fried!` |
| `maintenance` | warning | 6 | 1562 to 1599 | `Assembly ... degraded below 40% health` |
| `launch` | milestone | 7 | 1367 to 1459 | `... reached leo_return (..., BOOSTER CORE RECOVERED FOR REUSE)!` |
| `logistics` | info | 7 | 1368 to 1460 | `... arrived at leo_return from earth_tanegashima` |

Anomaly codes seen inside `subsystem_fault` messages: `thermal_bus` 194, `coolant_loop` 172, `avionics_seu` 7, `cryo_ullage` 7.

Not seen, but named in the docs: RFP award, contract settlement, RUD (docs_protocol.txt line 383: "thermal runaway, RUD, fault, contract settlement, RFP award, etc."). Their real category names are unknown.

### Site telemetry keys and the seven hazards (FLIGHT_VM_SPEC.md section 3 and 4.2)

The seven hazards are the seven autonomy-stand scenarios: `lunar_night`, `cme_storm`, `cryo_boiloff`, `silica_glaze`, `high_heat`, `kessler_debris`, `orbital_conjunction` (FLIGHT_VM_SPEC.md section 4.2; live `/SKILL.md` line 144).

Hazard keys in `telem` (section 3): `sel_latched`, `edac_seu_count`, `flare_active`, `cme_eta_ticks`, `in_conjunction`, `collision_risk_pct`, `orbital_debris_t`, `bus_temp_k`, `loop_a_kpa`, `loop_b_kpa`, `lox_ullage_kpa`, `lh2_ullage_kpa`, `lch4_ullage_kpa`, `auger_glaze_mm`, `stack_fouling`, `solar_dust_coat`, `battery_pct`, `solar_flux`, `ticks_to_lighting_change`, `health`, `tps_integrity`, `has_active_fault`, `anomaly_code`, `fault_stress`.

Latch rule: a `VmError` or an unhandled `sel_latched` leaves the last actuator commands latched at full power draw (section 1).

Which keys each site program reads (grep of `team-sample/site_sw/*.py`):

| Program | Where | Reads | Does not read |
|---|---|---|---|
| `site_fdir_v1.py` | in the running container; bound as `site-8e97aaf2` to all 6 buses at ticks 1383 to 1462 | `sel_latched`, `edac_seu_count`, `collision_risk_pct`, `flare_active`, `cme_eta_ticks`, `battery_pct`, `solar_flux`, `bus_temp_k`, ullage, `solar_dust_coat`, `auger_glaze_mm` | `loop_a_kpa`, `loop_b_kpa`, `in_conjunction`, `stack_fouling`, `anomaly_code` |
| `site_fdir_v2.py` | host disk only | v1 plus `loop_a_kpa` | `in_conjunction`, `stack_fouling` |
| `site_fdir_v4.py` | host disk only (20:18 UTC) | `sel_latched`, `edac_seu_count`, `collision_risk_pct`, `in_conjunction`, `flare_active`, `cme_eta_ticks`, `battery_pct`, `solar_flux`, `bus_temp_k`, `loop_a_kpa` | ullage, dust, glaze, fouling |
| `lifter_safe_v1.py` | host disk only (20:17 UTC) | `sel_latched`, `edac_seu_count`, `collision_risk_pct`, `in_conjunction`, `flare_active`, `bus_temp_k`, `loop_a_kpa`, `loop_b_kpa` | ullage (sets `cryocooler_kw` 0) |

Later programs were uploaded by teammates' manual plans, not by the controller: `site-v2-a30770bf` (tick 1506), `site-v3-4decfe5f` (tick 1538), `site-safe-200638` (tick 1606). Source: `action_receipts` where summary mentions "site".

The spent lifter stages never had a site program bound (no bind receipt names a lifter assembly). The server's own messages call them "unautonomous/unpowered" and "uncontrolled".

### Weather, comms, thermal, markets (PHYSICS_SPEC.md)

- Weather (section 2): 18 storm fronts; `clearance` is `clear`, `caution` or `scrub`; `scrub` aborts on the pad unless `weather_override: true`. Seen in `telemetry_pulses` at tick 2492: clear 2008, caution 119, scrub 268 pulses; 134 `weather_change` triggers.
- Comms (section 5): `high_gain_pass`, `low_rate_beacon` (commands go to the store-and-forward queue), `occluded_blackout`. Seen: 3558 vitals rows, all `high_gain_pass`; `command_queue_len` max 0; `commands_queued` 0 rows.
- Thermal (section 5): freeze below 218 K, battery derate below 238 K, throttle 345 to 410 K, runaway above 395 K at minus 28% health per tick, wreck at health 0.05 or less. Compute derates above 335 K.
- Cryo (section 5): relief valves vent above 285 kPa ullage.
- Markets (section 6): spot AMM, four macro demand curves, per-tick P2P batch orderbook, NEV formula.
- Credit (live `/SKILL.md` line 201): $1,000,000 ceiling, 2% fee on draw, 0.00015 per tick interest, $2,500,000 once orbit is achieved. `max(credit_debt)` over all pulses is 0.

### Live `/v1/schema` (version 18.3.0, read at tick 2357)

Enums present: `commodities` (18), `consortium_leg_kinds` (`commodity_delivery`, `sustained_power`, `relay_coverage`, `body_survey`), `flight_phases` (5), `modules` (27), `order_sides`, `propellants`, `service_kinds` (8), `transfer_modes`. `retention_window_ticks: 32` (the local docs say 16; the live server wins). It also lists `GET /v1/company/events` at $0, which I did not call because it is not on the free list in my brief.

`/v1/health` at tick 2357: `paused: false`, `submissions_locked: false`, `registration_locked: false`, 63 companies, `tick_ms: 2500`.

### mission-control triggers (tick 2492)

Query: `select kind,severity,count(*),min(tick),max(tick) from triggers group by kind,severity`.

| Kind | Count | Subscribed by (live `agents.toml`) |
|---|---|---|
| `tariff_change` | 1627 | competitor_intel |
| `event_warning` | 416 (392 warning, 24 alert) | flight_ops_watcher |
| `rank_change` | 337 | competitor_intel |
| `assay_discovery` | 153 | survey_analyst (disabled) |
| `weather_change` | 134 | nobody |
| `new_listing` | 96 | nobody |
| `assembly_fault` | 44 | flight_ops_watcher |
| `rival_nev_drop` | 36 | competitor_intel |
| `failed_receipt` | 10 | flight_ops_watcher; crash_diagnostician only if the summary matches its crash pattern |
| `flight_playback` | 7 | flight_ops_watcher |
| `new_public_utility` | 5 | competitor_intel |
| `new_rfp` | 4 | nobody in agent-ops (comment: "the controller bidder handles them"; that bidder is off) |
| `rfp_status_change` | 3 | contracts_scout |
| `epoch_reset` | 3 | nobody |
| `stream_gap` | 3 | nobody |
| `rfp_bid_count_change` | 1 | nobody |
| `dm_received` | 1 | negotiator_comms (disabled) |
| `ingestor_bootstrap` | 1 | nobody |

Documented in `mission-control/README.md` "Trigger bus" but with zero rows: `event_rfp_award`, `event_contract_settled`, `event_first_orbit`, `event_booster_recovered`, `event_arrived`, `geoscan_flush`, `new_consortium`, `contract_state_change`, `price_move`, `comms_mention`, `epoch_archived`, `dsn_skipped`, `server_paused`, `server_resumed`, `ingest_parse_error`.

`flight_playback_failed` is not a mission-control kind. agent-ops derives it from a `flight_playback` trigger with severity warning or worse (`agent-ops/backend/agent_ops/engine.py` line 153).

Inference: the three `event_first_orbit` / `event_booster_recovered` / `event_arrived` kinds never fired because the real server names those events `launch` / `milestone` and `logistics` / `info`. I did not read the mapping code in `persist.py` beyond line 147.

## Owners: evidence

### Controller (deterministic loop)

- Live config is `config/match.toml` (`docker inspect team-controller`, env `CONTROLLER_CONFIG`). In it: `[relaunch] enabled = false`, `[rfp] enabled = false`, `[macro_sell] enabled = false`, `[quotes] enabled = false`, `allowed_clearance = ["clear"]`, `draw_credit_usd = -1`.
- All 7 missions are `DONE` (controller `wf` table). `policy:relaunch_count` is 6, equal to `max_missions`.
- What the loop reacts to, from `team-sample/controller/daemon.py`:
  - `telemetry_pulse` updates the view (lines 146 to 156).
  - `action_receipt` is matched to pending actions; an unmatched one is stored (lines 157 to 159).
  - `flight_playback` and `event` go to active missions; warning events are logged to the timeline (lines 160 to 169). Timeline has 392 `event` rows: a log, not a response.
  - No pulse for 5 s: falls back to `whoami` (lines 173 to 185).
- Missions, from `missions.py`: weather hold while clearance is not allowed (lines 400 to 419); retry a failed step up to `max_step_retries` then `FAILED` (line 126); flight outcome decides `ARRIVED` or `FAILED` (lines 457 to 466); a missed playback is recovered from `/v1/company/events` (lines 192 to 206); a cash shortfall draws credit (lines 166 to 184).
- Policy, running container version: `_endgame` repays credit in the last 360 ticks; `_idle_repay`; `_retry_first_orbit` only after a human clears a failed mission. Host line numbers 265 to 337 in `policy.py`; the container file is older.
- A failed mission blocks relaunch until a human posts `/v1/clear/<id>` (`policy.py` lines 61 to 66). This is a human gate inside the controller.
- Stream: `stream.py` handles epoch reset, eviction gap (logged only) and `stream_lagged` backfill (lines 55 to 91 of the file). It takes no cold-recovery snapshot.
- Plans run so far (controller `plans` table): 9, all from `http:172.18.0.1`, all with a human `approved_by`: `thermal-fix-v2-1` (failed), `coolant-fix-1`, `thermal-fix-1`, `save-buses-200638`, `scrap-bus3-1` (failed), `peering-zero-1`, `dm-banjo-1`, `sell-salvage-1`, `sell-salvage-2`.

### agent-ops

- Roster and triggers: live `agent-ops/config/agents.toml` (modified 20:24 UTC). Disabled: `survey_analyst`, `negotiator_comms`, `transfer_window_scout`.
- Calls so far (`GET :8300/api/agents`, tick 2516): competitor_intel 105, flight_ops_watcher 45, market_analyst 38, coordinator 10, contracts_scout 8, crash_diagnostician 2.
- Gate: `[policy] coordinator_may_approve = false`, `auto_approve = false`, `rfp_bond_coordinator_max_usd = 0`. `policy.py` classes: `never` for `weather_override`, deletes and `scrap_assembly`; `human` for launches, credit draws, software, builds and the default; `coordinator` for comms, listings, tariffs, peering, contract accept; `auto` for cancels, `repay_credit`, small spot trades and in-band orders. With both switches false, every class waits for a person. No standing orders exist (`GET /api/standing-orders` returns `[]`).
- Output: 40 cards (37 expired, 3 ranked), 4 plans, all expired (`GET /api/cards`, `/api/plans`). The four plans were sensible (throttle buses at tick 1460, repair lifters at 1460 and 1517, repair buses at 1579) and nobody approved them.

### Teammates' services

- `rfp-watch` (systemd, active): polls `/v1/rfps` every 15 s, files an ops-console ticket, never bids (`rfp-watch/rfp_watch.py` lines 1 to 9). 3 alerts so far, all fit `NO`.
- `weather-watch` (systemd, active): read-only verdict `GO` / `HOLD` / `NO_GO` (`weather-watch/README.md`). Alerts: 127 verdict changes, 41 `front_building`, 31 `scrub_start`, 30 `scrub_end`, 7 `mission_waiting_go`.
- `ops-console` (systemd, active): rule monitors and agents that file tickets; "read-only toward the match" (`ops-console/README.md`). I did not count its tickets.
- mission-control dashboard alerts (`GET /api/alerts`): report only.

## Teammate's knowledge dump (snapshot 20:45 UTC)

Local copy `/tmp/insight-knowledge/` (from `/root/DurableSwarm/insight-knowledge/` on the VM). Its own tags are REAL, MOCK, SIM and INFERRED; I repeat them here.

Events it adds or sharpens (each is a row in the matrix):

- **Coolant-loop leak** (REAL, `README.md` section 1): every asset got a Loop-A leak within 5 to 15 ticks of arrival. None of the seven autonomy-stand scenarios covers it. This matches my count of 172 `coolant_loop` anomalies.
- **Debris wear** (INFERRED by the teammate, section 1): health on cool, fault-free buses fell 0.1 to 0.2% per tick at 42 t or less of added debris, and 1.6% per tick at 124 t. Not in the docs. New row.
- **Data fees** (`dsn_downlink_cost`, section 2): reached $183k and stopped after `set_peering_policy` with $0 ceilings at tick 1864. The cause (automatic peering) is tagged INFERRED. I could not find the field in mission-control's `whoami` rows, so the number is the teammate's.
- **Insurance** (`matchkit_docs/00_game_rules_digest.md` line 26): `insured: true` costs 8% and pays 45% on RUD. Our kits are built insured (`match.toml` `[payload] insured = true`). No payout is recorded for the buses lost in orbit. New row.
- **Site password gate** (`matchkit_docs/04_unknowns.md` U10; live `/SKILL.md` line 107). New row.
- **RFP shape** (REAL, `real_server_samples/real_rfps.json`, tick 858): rows have no `status` field; kinds are `sustained_power`, `comms_coverage`, `body_survey`, `commodity_delivery`. The controller bidder only handles `orbital_delivery` (`config.py` `RfpCfg.kinds`), which the real server does not offer.
- Powered, programmed buses evaded 10 of 10 conjunctions; strikes only hit unpowered or dead assets (REAL, section 1). mission-control has 11 "Conjunction avoided" events.

Human decision rules that name an owner (`matchkit_docs/03_decision_rules.md`): R2 scrub longer than 120 ticks goes to the Captain; R3 a failed flight needs diagnosis then `POST /v1/clear/<mission-id>`; R4 a won RFP under 40 ticks from its deadline goes to the Captain; R8 controller or ingestor down more than 10 ticks is restarted by hand; R12 a rank fall of 5 or more places is investigated by a person.

Staged fixes, not live (`plan_and_patches/`, and `README.md` section 4: "not flown", "unit-tested only"):

| Fix | File | Covers | Live? |
|---|---|---|---|
| Site program v4 | `plan_and_patches/site/site_fdir_v4.py` | leaking loop isolation, compute taper 306 to 320 K, 70% cap, conjunction evasion, memory scrub | no; passed 3 real stand scenarios. Its md5 differs from the host copy `team-sample/site_sw/site_fdir_v4.py`, so two versions exist |
| Lifter program | `plan_and_patches/site/lifter_safe_v1.py` | spent upper stage: no duty, cryocooler off, loop isolation, evasion | no; same md5 as the host copy |
| Fleet-health gate | `plan_and_patches/controller/fleet_gate.patch` | no relaunch until each bus survives 300 ticks; safe mode; repair; scrap of the spent stage | no; on host disk, not in the running container. The dump's `policy.py` md5 differs from the host file, so the host has moved on |
| Emergency safe-all | `plan_and_patches/controller/safe_all.sh` | duty 0 and disabled on every bus, sent as a plan | manual script; needs `approved_by` |

The dump confirms the live `/docs/*` pages and `/v1/openapi.json` are not readable.

## Limits of this inventory

- mission-control has no packets before tick 157, and three unrecoverable gaps at ticks 314, 950 and 1966. Counts are lower bounds.
- Event category, severity and anomaly-code lists are what we have seen, not a published enum.
- I did not read the container's `policy.py` line by line; I diffed it against the host file. Line numbers cited for `policy.py`, `missions.py` and `config.py` are for the host files.
- ops-console ticket counts and the ops-console rule monitors' exact coverage were not measured.

## New questions

1. Should the host controller code (fleet watch, spent-stage scrap) be deployed before anything is launched again, and who decides?
2. With no assemblies left, which rows of the matrix can still move NEV before tick 10080? Most off-Earth rows are dormant until we fly again.
3. Who reads DMs? The only DM so far is our own, and `negotiator_comms` is disabled on purpose.
4. Is `GET /v1/company/events` safe to add to the free list? The live schema prices it at $0 and the controller already calls it.

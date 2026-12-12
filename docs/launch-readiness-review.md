# 14: Is the staged launch ready to fly?

Research for ticket [14](../issues/14-is-the-staged-launch-ready.md). Read-only, $0 spent, nothing sent to the game. Read between 21:16 and 21:24 UTC, Dec 12 2026 (ticks 3190 to 3403). Times are UTC (PST + 8 h). "VM" paths are under `/root/swarm-hackathon/`. "RUN" is the code inside the running `team-controller` container (image `46a951c280d6`, started 20:00:29), "IMG" is `swarm-hackathon/team-controller:latest` (`2ff87406486d`, built 20:19:11), "HOST" is `team-sample/` on the VM disk. "CDB" is `/data/controller.db` opened read-only; "MC" is mission-control's read-only SQL. Anything marked **inference** was not observed directly.

## Summary: NO-GO as staged

- **A restart on the newest image with today's config launches nothing.** `match.toml` has `[relaunch] enabled = false`, and if that is flipped the fleet-health gate still refuses, because the six dead buses are "missing from telemetry".
- **If both are cleared, the launch spends about $436k and then fails on the pad.** IMG and HOST carry the old flight software with docstrings and tuples, which the real server rejects with `compile_error`. The controller would buy the lifter, the fuel and the kit, then fail three times at `upload_flight_software`.
- **The paid stand step is also broken in IMG.** It accepts only `orbit_achieved`; the real stand returns `success`. With correct flight software it would pay $2,000 and then mark the mission FAILED.
- **Restarting the existing container crashes it.** RUN's config loader rejects the new `health_gate` key in `match.toml` (`ValueError`), and the container restarts forever.
- **The program that would fly is `site_fdir_v4`** (IMG copy, uploaded as `site-4fce2860`). `site_probe_v5` and `site_beam_v5` are not in the image and cannot fly without a rebuild. `site_beam_v5` changed again at 21:23 while I was reading it.
- **The $650k cash floor is not in force.** `branch.toml` is merged last and sets `cash_reserve_usd = 260000`. The controller's cost check passes easily either way; it prices the lifter at $0.
- **Flight 7 flew with about 12% less Stage-1 thrust from liftoff.** The local twin does not reproduce it, the cause is unknown, and the next lifter would reuse the same core.
- The ascent closes in the local sweep for the 11.1 t probe kit (60 of 60, 7.7 t or more of propellant left).

## Files relied on (modification time, UTC)

| File | mtime | md5 (first 8) |
|---|---|---|
| VM `team-sample/config/match.toml` | 20:49:52 | 74db9f9f |
| VM `.local/triage/branch.toml` (merged last) | 20:00:19 | |
| VM `playbook/match_overrides.toml` | 20:18:53 | |
| VM `playbook/remerge.sh` | 08:26:15 | |
| VM `team-sample/site_sw/site_fdir_v4.py` (same bytes in IMG) | 20:18:36 | 72f897c0 |
| VM `.local/site_probe_v5.py` | 21:06:45 | 5c0bf46d |
| VM `.local/site_beam_v5.py` | 21:14:16, then **21:23:07** | 74c726c7, then 146679b8 |
| VM `.local/manual/site_fdir_v4.py` | 20:45:38 | 130ea4a7 |
| VM `team-sample/controller/policy.py`, `missions.py`, `config.py` | 20:18:36, 20:17:34, 20:17:34 | |
| VM `team-sample/controller/qualify.py` | 07:33:13 | 94410eca |
| VM `team-sample/flight_sw/ascent_v1.py`, `booster_asds_v1.py` | Dec 11 08:57, Dec 12 08:10 | |
| VM `.local/manual/ts-realvm/flight_sw/ascent_v1.py` | 19:43:21 | 2a2e76b8 |
| VM `team-sample/sim/site_twin.py` | 20:57:18 | |
| VM `/tmp/research-04/SKILL.md` (live copy) | 20:38:03 | |

Re-checked at 21:23:29 (tick 3403): only `site_beam_v5.py` and its two stand files had changed since my 21:16 copy. Cash was $1,119,585.17, which is $1,500 lower than the brief (two more $750 stand runs). The running container was still `46a951c280d6`.

## 1. Site programs

### Which program would fly

`site_fdir_v4`, the copy baked into IMG at `/app/site_sw/site_fdir_v4.py` (md5 72f897c0, identical to HOST).

- `match.toml` line `site_script = "site_sw/site_fdir_v4.py"`.
- The controller reads it with `cfg.path(pl.site_script).read_text()` and names it `site-<sha256(src + NUL)[:8]>` (IMG `controller/missions.py:503-504`). For these bytes that is `site-4fce2860`.
- Only `config/` and `designs/` are mounted into the container (`docker-compose.yml:65-68`, `docker inspect` mounts). `site_sw/` comes from the image.
- CDB `kv` holds only `site_program:site-8e97aaf2` (v1), so v4 would be uploaded fresh with `upload_site_autonomy`, then bound, then `set_policy enabled=true duty_cycle=0.7` (`missions.py:505-510`). These exact bytes have never been sent to the real server.
- `site_probe_v5.py` and `site_beam_v5.py` exist only in `.local/`. To fly either one a teammate must copy it into `team-sample/site_sw/`, change `site_script`, and rebuild the image.

### How the four files differ

| File | Size | What it is |
|---|---|---|
| `team-sample/site_sw/site_fdir_v4.py` | 4,058 B | Staged v4. Numeric loop codes (0 stowed, 1 A, 2 B, 3 dual). Isolates a loop below 90 kPa or dropping 6 kPa per tick. Duty 1.0 at 306 K falling to 0 at 320 K, hard cap 0.7, cap 0.55 on one loop, rise limited to 0.12 per tick. Evades at risk above 0.8. Cryocooler always 0. |
| `.local/manual/site_fdir_v4.py` | 6,130 B | A different, earlier v4 (20:45). Target 322 K, PI control on the peak of the last two readings, `auto_repair` below health 0.985. This is the parent of both v5 files, not the staged v4. |
| `.local/site_probe_v5.py` | 7,421 B | Manual v4 plus fuzz fixes P1 to P6: a `num()` guard that replaces None, NaN, strings and out-of-range sensor values with the last good value; blind mode when bus temperature is invalid or frozen for 3 ticks; no radiator stow at high duty when cold; best-of-four loop choice from pressures when both loops degrade; evade and loop choice kept on a latch-up tick; a loop flag cleared after 6 steady ticks. Cryocooler up to 95 kW when ullage is above 225 kPa. |
| `.local/site_beam_v5.py` | 8,216 B at 21:14, 8,012 B at 21:23 | Probe v5 plus P9 (cryocooler gate) and P10 (`enabled = False` when both loops are lost and the bus is above 345 K). The 21:14 version capped the cooler at 25 kW and required propellant on board. The 21:23 version removed the propellant test and put the cap back to 95 kW. |

The staged v4 and the v5 line do not share a control law. v5 is not "v4 plus fixes" relative to the file that would fly.

### Linter

Lax linter (`team-sample/tools/lint_vm.py`, Dec 11 08:48) and strict linter (RUN `tools/lint_vm.py`, which adds the real-server rules: no triple-quoted strings, no tuples), entry `step_site`: all four site files pass both. None has a docstring.

### Local twin (`python3 -m sim.site_twin`, HOST `site_twin.py` 20:57:18, run on this Mac)

Outcome, minimum health, ticks above 335 K:

| Scenario | staged v4 | probe v5 | beam v5 (21:14) | beam v5 (21:23) | manual v4 |
|---|---|---|---|---|---|
| `lunar_night` | survived 0.995, 0 | survived 0.808, 7 | survived 0.808, 0 | survived 0.808, 6 | **degraded 0.682**, 6 |
| `cme_storm` | survived 0.995, 0 | survived 0.999, 8 | survived 0.999, 0 | survived 0.999, 8 | survived 0.999, 8 |
| `cryo_boiloff` | survived 0.899, 0 | survived 0.933, 17 | survived 0.922, 0 | survived 0.933, 17 | survived 0.931, 19 |
| `silica_glaze` | survived 0.995, 0 | survived 0.999, 8 | survived 0.999, 0 | survived 0.999, 8 | survived 0.999, 8 |
| `high_heat` | survived 0.995, 72 | survived 0.998, 72 | survived 0.998, 72 | survived 0.998, 72 | survived 0.998, 72 |
| `kessler_debris` | survived 0.995, 0 | survived 0.999, 8 | survived 0.999, 0 | survived 0.999, 8 | survived 0.999, 8 |
| `orbital_conjunction` | survived 0.995, 0 | survived 0.999, 8 | survived 0.999, 0 | survived 0.999, 8 | survived 0.999, 8 |
| `coolant_leak` replay | survived 0.995, 0 | survived 0.998, 3 | survived 0.998, 3 | survived 0.998, 3 | survived 0.998, 2 |
| contract check | ok | ok | ok | ok | ok |

- In the twin, staged v4 runs coolest. It ends every scenario except `high_heat` near 303 K.
- The v5 line settles at 343 to 348 K in the twin, inside the compute throttle band (see the review below), and loses 19% health in `lunar_night`.
- Finding 06 already showed that the seven twin scenarios do not separate survivors from the v1 that lost the fleet. Only the `coolant_leak` replay does.

### Real stand results (files in VM `.local/`, $750 each)

| File (mtime) | Scenario | Survived | Min health | Overheat ticks | Brownout ticks | What the trace shows |
|---|---|---|---|---|---|---|
| `stand_high_heat_site_probe_v5.json` (21:06:45) | `high_heat` | yes | 1.0 | 0 | 0 | Bus pinned at 345.7 K. Duty 0.41, 0.12, then **0.0 for 70 of 72 ticks**. It isolated Loop A (`coolant_loop` 2 for 71 ticks) with Loop A steady at 218 kPa and Loop B at 240 kPa. |
| `stand_kessler_debris_site_probe_v5.json` (21:06:46) | `kessler_debris` | yes | 1.0 | 0 | **34** | Cryocooler at 95 kW for 35 ticks, battery to 0, `power_ratio` 0.621. 14 conjunctions avoided. |
| `stand_kessler_debris_site_beam_v5.json` (21:14:17, since overwritten) | `kessler_debris` | yes | 1.0 | 0 | 0 | Cooler at 25 kW for 35 ticks, battery never below 465 kWh. |
| `stand_high_heat_site_beam_v5.json` (21:21:00) | `high_heat` | yes | 1.0 | 0 | 0 | Same as probe v5: duty 0 for 70 ticks. |
| `stand_kessler_debris_site_beam_v5.json` (21:23:08) | `kessler_debris` | yes | 1.0 | 0 | **23** | The 21:23 edit brought the brownout back. |
| `stand_*_site_fdir_v4.py.json` (20:17) | `high_heat`, `kessler_debris`, `orbital_conjunction` | yes | 1.0 | | | From finding 06: run on bytes that differ from the staged v4. |

- The Loop A isolation in `high_heat` is a false leak flag: v5 compares the first reading with a remembered default of 240 kPa, and 240 − 218 = 22 exceeds `DROP_LEAK = 4.0` (`site_probe_v5.py`, loop-health block). On the real bus Loop A arrived at 179 kPa and leaking, so the same rule would isolate it at once, which is the wanted result there.
- Surviving `high_heat` with duty 0 means no revenue in that scenario.

### Review against live `/SKILL.md` sections 4.3 and 6.3

| Rule (SKILL.md line) | staged v4 | probe v5 / beam v5 |
|---|---|---|
| `coolant_loop` accepts `0\|1\|2\|3` or the four names (412) | Numeric codes. Valid. | Names and numbers. Valid. |
| Nominal 238 to 345 K, runaway damage above 395 K (338) | Duty 0 from 320 K; hard 0 at 345 K. | Target 322 K, high 340 K, safe 372 K. |
| Compute junction factor 1.0 only for 218 to 335 K, linear throttle to 385 K (347) | Stays under 335 K by design. | Twin settles at 343 to 348 K, so compute would be throttled about 20% (**inference** from the twin, not from the stand). |
| `VmError` or `sel_latched` leaves the last commands latched at full power (389) | Power cycle, duty 0, loop and evade still commanded. Every read goes through `.get()`. | Same, plus the `num()` guard. v4 does arithmetic on raw values, so a None or string reading would raise (v5 header, P1). |
| `evade_conjunction` | Risk above 0.8 or `in_conjunction`. | Risk above 1.2 or `in_conjunction`; an unreadable risk sensor counts as a conjunction. |
| Spent upper stage: more than about 9 kW of cooler overheats it (339) | Cooler always 0. Safe on a stage, no response to boil-off. | Cooler up to 95 kW (25 kW only in the 21:14 beam). Must not be bound to a spent stage. |
| Power | Eclipse battery budget, sheds on low battery and low `last_power_ratio`. | Brownouts on the real stand whenever the 95 kW cooler runs. A compute bus carries no propellant, so ullage should stay low (**inference**). |

### Hazards with no response or no evidence

- **Staged v4, no response in code:** `cryo_boiloff`, `silica_glaze`, slow health wear (`auto_repair` is not driven by health below 0.985 as in v5). Unchanged from finding 06.
- **Staged v4, no real-server evidence for the bytes that would fly:** all seven scenarios. The three stand runs used other bytes.
- **Probe v5 and beam v5, no real stand run:** `lunar_night`, `cme_storm`, `cryo_boiloff`, `silica_glaze`, `orbital_conjunction`.
- **All programs:** the coolant leak has only the local replay, at an assumed radiator model (`site_twin.py` header, "ASSUMED").

## 2. Controller

### Three versions

| | RUN (container, `46a951c280d6`) | IMG (`:latest`, `2ff87406486d`) | HOST (`team-sample/`) |
|---|---|---|---|
| `controller/` code | Old | New | Same as IMG (`diff -rq` is empty) |
| Fleet-health gate | No | Yes (`policy.py:70-76`, `169-205`) | Yes |
| Spent-stage scrap | No | Yes (`missions.py:517-529`) | Yes |
| Booster-discount fix | **No** (`missions.py:577` looks for "recovered booster") | **No** (`missions.py:590`, `614`) | **No** |
| Loads today's `match.toml` | **No**: `ValueError("unknown config key 'health_gate' for RelaunchCfg")` | Yes | Yes |
| Flight software | Real-VM version, `#` comments, no tuples: `ascent-a8eb507f`, `booster-d482e8b8` | **Docstrings and tuples**: `ascent-d5cc8f0e`, `booster-097a289b` | Same as IMG |
| `qualify.py` stand check | `outcome in ("success", "orbit_achieved")` (line 62) | `outcome == "orbit_achieved"` only | Same as IMG |
| `tools/lint_vm.py` | Strict (real-server rules) | Lax | Lax |
| Site programs in `site_sw/` | v1 only | v1, v2, v4, `lifter_safe_v1` | IMG plus v3 |

- The config-load failure was reproduced on this Mac by loading the VM's `match.toml` with RUN's `controller/config.py`.
- RUN's flight software is byte-identical to `.local/manual/ts-realvm/flight_sw/` (md5 2a2e76b8, d4eac9be). RUN's `qualify.py` (md5 13cf174b) is in neither tree on disk.
- HOST differs from IMG only in `config/match.toml` (mounted, so HOST wins), `sim/site_twin.py` and `site_sw/site_fdir_v3.py`. None of these affects what flies.

### How a restart happens, and what config it reads

- `playbook/remerge.sh:11` runs `CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build --force-recreate team-controller`. That recreates the container on IMG.
- `CONTROLLER_CONFIG` is not set in `.env`. A compose command without it uses `config/controller.toml` (`docker-compose.yml:64`), which has no payload and no relaunch.
- `CONTROLLER_HITL` is empty in `.env`, so `[qualify] hitl_enabled = true` from `match.toml` applies (`config.py:187-188`). The running container was started with `CONTROLLER_HITL=0`.
- `docker restart` or `docker compose restart` keeps the old image and crash-loops on the config (`restart: unless-stopped`).

### Step by step on IMG with today's `match.toml`

Persisted state (CDB): seven missions, all DONE; `policy:relaunch_count = 6`; `reached_orbit = true`; `lifter_nodiscount:bp_starter_lifter_mk1 = true`; no `cleared:*` keys; no `hitl:*` keys; `program:ascent-a8eb507f` and `program:booster-d482e8b8` known.

1. **Boot.** Warm restart, missions resume, nothing is active (`daemon.py:72-130`).
2. **Policy tick.** `policy.py:44` calls `_relaunch()` only when `relaunch.enabled` is true. `match.toml` has `enabled = false`, from `.local/triage/branch.toml` ("PAUSED by user request tick ~1446"), which `remerge.sh` merges last. **The controller does nothing.** This is the outcome today.

If a teammate sets `enabled = true`:

3. **`max_missions`.** 6 < 7, passes (`policy.py:67-69`). One launch is allowed.
4. **Fleet-health gate.** `fleet_buses()` returns every mission with a `payload_asm` that has not been cleared (`policy.py:102-112`). That is six buses, none in telemetry. `_bus_bad(None)` returns "missing from telemetry (destroyed?)" and the gate returns false (`policy.py:115-117`, `186-189`). **The controller logs "relaunch held by fleet-health gate: relaunch-1 bus asm-37788: missing from telemetry (destroyed?)" and stops.** Zero assemblies does not open the gate; six uncleared dead buses close it.

If the six buses are cleared (`POST /v1/clear/bus-<asm>`, `http_api.py:77-81`) the gate returns true (`policy.py:190-191`, no buses) and:

5. **Cost check** (`policy.py:85-91`, mode "afford"): need = lifter + fuel + kit + `cash_reserve_usd`.

   | Term | Controller's figure | Expected real cost |
   |---|---:|---:|
   | Lifter (`lifter_cost`) | **$0** | about $133,342 (**inference**: $129,045 last time plus $4,297 wear per reuse, finding 05) |
   | Fuel (`fuel_cost`, 414.07 t LOX, 90.2 t LCH4, 15.73 t LH2, +10%) | $165,904 | about $148,000 (relaunch-6 paid $147,900) |
   | Kit (`payload_cost`, 1 cluster + 4 radiators + 2 arrays + frame, ×0.9, ×1.08 insured) | $208,980 | $154,800 (**inference**: the last kit cost exactly 0.8 × list × 0.9) |
   | Reserve | $260,000 | |
   | **Need** | **$634,884** | **about $436,000 of spend, plus $2,000 for the stand** |

   Cash $1,121,085 plus 98% of $2.5M credit headroom covers it. `_bus_pays_back` returns true because revenue is zero (`policy.py:522-523`). **The cost check lets the launch go ahead.** With a $650,000 reserve the need is $1,024,884 and it still passes.
6. **Mission `relaunch-7` starts** with the probe modules; `relaunch_count` becomes 7 (`policy.py:95-99`).
7. **PLANNED.** Local lint and sweep at payloads 0 and 11.1 t (free). Then the paid stand, `hitl_once` (`missions.py:265-275`, `qualify.py:47-70`), $2,000 once per script, site, azimuth, blueprint and payload.
8. **QUALIFIED.** `_ensure_cash` then `build_assembly` of `relaunch-7-lifter` (`missions.py:281-296`).
9. **BUILT.** Three `spot_trade` buys and `refuel_assembly` (`missions.py:345-368`).
10. **FUELED, kit.** `register_blueprint`, then `build_assembly` packed and insured (`missions.py:298-338`).
11. **FUELED, software.** `upload_flight_software` for any program name not in `kv`, then two `bind_flight_software` (`missions.py:370-398`).
12. **AWAITING_WEATHER.** Launches only on clearance "clear" (`missions.py:404-432`), `launch_transit` at azimuth 46.015 with the kit.
13. **LAUNCHED to RECOVERED.** Waits for the flight playback and the booster result.
14. **DEPLOYING.** `deploy_kit`; then `upload_site_autonomy` (`site-4fce2860`), `bind_site_autonomy`, `set_policy enabled duty 0.7`; then `scrap_assembly` on the lifter's upper stage (`missions.py:488-535`). A rejected scrap logs a warning and the mission still ends DONE. No program is bound to the spent stage.
15. **Afterwards.** `fleet_watch` may send `set_policy` (duty 0.3 on an alarm, off above 380 K) and `repair_assembly` below health 0.7 (`policy.py:129-167`).

### What actually happens at steps 7 and 11 on IMG

- **Step 7.** IMG's ascent script starts with a docstring. The real stand answered that with HTTP 400 `compile_error`, "line 1: unterminated string literal", fee $0 (VM `.local/manual/hitl_ascent_tanegashima_az90.json`, 19:18:41), and the tuple form with "line 46: unexpected token Comma" (`..._try2.json`, 19:18:57). The controller treats a stand that did not run as a warning and continues: "flying on the local sweep alone" (`missions.py:271-275`).
- **Steps 8 to 10** then spend about $436k.
- **Step 11.** The names `ascent-d5cc8f0e` and `booster-097a289b` are not in `kv`, so both sources are uploaded. The server rejects them (**inference**: the same compiler error as on the stand). After `max_step_retries = 2` the mission is FAILED (`missions.py:126-131`) with a fuelled rocket and a packed kit on the pad. `relaunch_count` is already 7, so nothing retries.
- **If only the flight software is fixed,** step 7 pays $2,000, the stand returns `outcome: "success"` (`..._try3.json`, 19:19:15; MC `flights.outcome = 'success'` on all seven flights), IMG's `qualify.py:62` sets `ok = False`, and `missions.py:269-270` fails the mission with "HITL qualification did not reach orbit". Nothing else is bought, but the one allowed mission is used up.

### The checks the ticket asked about

| Check | Result at cash $1,121,085 |
|---|---|
| Cash floor | The floor in force is $260,000, not $650,000. `playbook/match_overrides.toml:11` sets 650000, then `.local/triage/branch.toml` sets 260000 and wins. Passes at either value. At $650,000 the kit step would not refuse; it would draw about $22,000 of credit, because cash after lifter and fuel (about $838k) is under $208,980 + $650,000 (`missions.py:166-190`, **inference** from the figures above). |
| Fleet-health gate with zero assemblies | **Refuses** until six `cleared:bus-<asm>` keys exist. |
| `max_missions` | Allows exactly one. A FAILED mission still counts. |
| Booster-discount detection | Still broken in all three versions, and `lifter_nodiscount` is already latched true. It has no effect on the decision: the catalog the controller holds has no lifter price (`/data/catalog.json` blueprint is the `STARTER_FALLBACK` with `build_cost_usd: None`), so `lifter_cost` returns $0 with or without the discount (`missions.py:623-631`). The controller under-prices the lifter by about $133k; it does not over-price it by $45,800 as finding 05 expected. |
| Paid stand (`hitl_enabled`) | On. No stored result for this payload, so it runs. See steps 7 and 11. |

## 3. Ascent

### Local sweep

`python3 -m sim.ascent_sweep` on this Mac, flown scripts (RUN `ascent_v1.py`, `booster_asds_v1.py`), latitude 30.4, azimuth 46.015, 20 seeds, shear 0, 7 and 30 m/s:

| Payload | Orbit | Booster landed | Upper-stage propellant left (min / median / max) |
|---|---|---|---|
| 0 t | 60 of 60 | 60 of 60 | 16.5 / 20.6 / 22.9 t |
| 11.1 t (probe kit: 3.0 + 2.4 + 4 × 1.0 + 2 × 0.85) | 60 of 60 | 60 of 60 | 7.7 / 12.1 / 12.6 t |
| 12.35 t (flown kit) | 60 of 60 | 60 of 60 | 6.6 / 11.0 / 11.4 t |

The ascent closes. The probe kit is 1.25 t lighter than the flown kit and gains about 1.1 t of margin.

### Why flight 7 arrived with 2.0 t

MC `flights`, `phase = 'ascent'`:

| Flight (tick) | MECO time | MECO altitude, speed | S1 fuel at MECO | SECO | Δv spent | Peak g | Propellant left | Booster downrange |
|---|---|---|---|---|---|---|---|---|
| 1 (1367), no kit | 158.5 s | 59.3 km, 2,474 m/s | 46.0 t | 518.0 s | 9,504 | 4.01 | 18.2 t | 540 km |
| 2 (1380) | 164.0 s | 49.0 km, 2,551 m/s | 36.7 t | 567.5 s | 9,677 | 3.92 | 7.86 t | 380 km |
| 3 (1396) | 163.0 s | 56.6 km, 2,493 m/s | 36.1 t | 562.0 s | 9,643 | 3.95 | 8.22 t | 506 km |
| 4 (1412) | 163.5 s | 49.1 km, 2,564 m/s | 36.3 t | 564.5 s | 9,653 | 3.94 | 8.09 t | 384 km |
| 5 (1427) | 162.5 s | 49.6 km, 2,580 m/s | 36.2 t | 559.5 s | 9,613 | 3.97 | 8.46 t | 408 km |
| 6 (1443) | 163.0 s | 49.7 km, 2,579 m/s | 35.9 t | 561.0 s | 9,621 | 3.96 | 8.43 t | 407 km |
| **7 (1459)** | **184.5 s** | **44.1 km, 2,341 m/s** | 36.3 t | **664.0 s** | **10,501** | **3.65** | **1.98 t** | 319 km |

- Flight 7 burned the same Stage-1 propellant as flights 2 to 6 but took 21.5 s longer to do it.
- MC `flight_trace` (track `main`), flight 7 against flight 6, both at throttle 1.0 and liftoff mass 579.8 t: g-load at T+0 is 1.05 against 1.19; mass at T+15 s is 549.4 t against 545.4 t, a flow of 2.03 t/s against 2.29 t/s.
- So Stage 1 produced about 12% less thrust from ignition. One engine out of nine is 11.1% (**inference**: the size fits one engine; no event names it).
- Lower thrust means more gravity loss: staging 239 m/s slower and 5.6 km lower, fairing kept until 370.5 s instead of 293 s, and the upper stage burning 103 s longer. That is the missing 6.4 t.
- Payload, azimuth, scripts and the weather the controller recorded were the same on all six kit flights.
- The local twin cannot produce this: its worst case at 12.35 t leaves 6.6 t.
- **Unknown:** whether the thrust loss follows the core's reuse count. Flights 2 to 6 show no gradual trend, flight 7's core was on its sixth reuse, and the next lifter would reuse that core a seventh time. A second loss of the same size would leave about 3 t with the lighter kit (**inference**); a larger one would not reach orbit.

### Weather input

The controller's weather record is identical on all seven launches (`wind_shear_ms 7.06`, `cloud_cover 0.0585`; CDB `log`, LAUNCHED evidence) and in `/v1/status` at tick 3245. Only the clearance word is refreshed from `whoami` (`daemon.py:35-44`). The shear hold at `missions.py:414-419` therefore tests a stale number (**inference** from the identical values; I did not trace where the shear figure is first set).

## 4. Blockers, in order

| # | Blocker | Evidence | Smallest fix |
|---|---|---|---|
| 1 | IMG and HOST flight software is the version the real server rejects. A launch would spend about $436k and fail at upload. | Hashes `d5cc8f0e` / `097a289b` against flown `a8eb507f` / `d482e8b8`; stand 400s in `hitl_ascent_tanegashima_az90.json` and `_try2.json`; strict linter fails both IMG files. | Copy `.local/manual/ts-realvm/flight_sw/ascent_v1.py` and `booster_asds_v1.py` over the `team-sample/flight_sw/` copies and rebuild the image. Their names are already in `kv`, so nothing is re-uploaded. |
| 2 | IMG's stand check rejects the real stand's `success`. | IMG `qualify.py:62`; `hitl_ascent_tanegashima_az90_try3.json` `outcome: "success"`. | Start with `CONTROLLER_HITL=0`, as the running container does, or accept `"success"` on that line. |
| 3 | Restarting the existing container crash-loops. | `ValueError` reproduced with RUN `config.py` and today's `match.toml`. | Recreate with `playbook/remerge.sh` (which sets `CONTROLLER_CONFIG=config/match.toml`), never `docker restart`. |
| 4 | Relaunch is paused in config. | `match.toml` `[relaunch] enabled = false`, from `branch.toml`. | Set `enabled = true` in `.local/triage/branch.toml` and re-merge, once 1, 2 and 5 are done. |
| 5 | The fleet-health gate refuses while six dead buses are uncleared. | `policy.py:102-117`, `186-189`; CDB has no `cleared:*` keys. | `POST /v1/clear/bus-asm-37788`, `-37809`, `-37822`, `-37836`, `-37851`, `-37871` on the controller. |
| 6 | The site program that would fly has no real-server evidence for its bytes, and the team is testing a different one. | `site-4fce2860` never uploaded; v5 stand files are for `.local/` programs; `site_beam_v5.py` changed at 21:23. | Decide which program flies. Put it in `team-sample/site_sw/`, point `site_script` at it, rebuild, and run the stand on those exact bytes. |
| 7 | If the site upload is rejected after deploy, the bus sits with no program; the last fleet began leaking within 4 to 20 ticks. | `missions.py:503-535` uploads only after `deploy_kit`. | Upload the chosen program through an approved plan before launch, so a compile error shows while the kit is still on Earth. |
| 8 | Flight 7's thrust loss is unexplained and the same core would fly again. | Section 3. | No cheap fix found. Treat as an accepted risk, or ask the organisers whether reuse wear lowers thrust. |
| 9 | The $650k floor is not applied. Expected cash after launch is about $681k, about $31k above it. | `branch.toml` `cash_reserve_usd = 260000`. | Accept, or move the 650000 into `branch.toml`. The controller would then borrow about $22k for the kit rather than refuse. |
| 10 | The controller's costs are wrong: lifter $0, kit $54k high, discount text never matched. | Section 2 cost table; `missions.py:590`, `614`, `627`. | None needed for this launch. The check passes with real numbers too. |
| 11 | The shear hold reads a stale value. | Section 3. | Check live shear by hand before enabling. |

Unknowns: whether `scrap_assembly` is accepted for a spent stage at `leo_return` (the code tolerates a rejection); whether the kit insurance adds 8% (earlier kit receipts show no premium); whether probe v5's 343 to 348 K twin temperature would occur on the real bus.

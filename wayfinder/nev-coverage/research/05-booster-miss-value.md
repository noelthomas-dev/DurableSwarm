# 05 — Does the booster's 319 km miss cost NEV?

Read at ticks 2355–2416 (mission-control, controller DB, live `/SKILL.md` and `/v1/schema`). No metered calls, no actions. Dollar figures are from the server's own receipts and leaderboard rows unless marked **inference**.

## Answers

**Short version: the 319 km is not a miss, and it costs nothing.** The server logged that landing as `Stage-1 Booster LANDED on ASDS drone ship (0.7 m/s touchdown)!`. `pad_error_m` is just distance downrange from the launch pad, and any soft touchdown 20–680 km downrange is a valid drone-ship recovery.

### 1. How is a recovered booster appraised, and does pad error change its value, refurbishment or reuse?

- **Recovery is pass/fail.** A booster is recovered when entry Q ≤ 72 kPa, load ≤ 14.5 g, touchdown `v_surface_ms` ≤ 3.5 m/s, and it lands in either zone: RTLS (`pad_error_m` ≤ 1,500 m) or ASDS (`downrange_m` 20–680 km). The rules name one result, a stored `RecoveredBoosterCore`, with no grade for where it landed.
- **`pad_error_m` is not an error from a target.** Live schema: "abs(downrange_m) distance from launch pad (m; booster_landing RTLS <= 1500m)". For a drone-ship landing it is always tens to hundreds of km.
- **A stored core counts toward NEV** as `earth_pads_and_boosters_value` on our leaderboard row. Our seven samples fit this to the cent (the formula is my fit, **inference**; the values are observed):
  `core value = $63,663.24 × (1 − 0.06 × (flights − 1))`, where $63,663.24 = `salvage_value_factor` 0.8 × 0.62 × Stage 1 import cost $128,353.
- **A stored core cuts the next build.** `build_assembly` at an Earth spaceport takes 62% off Stage 1's share, "modulated by core wear". Observed: the discount at Tanegashima was $71,621 on the first reuse and shrank by $4,297 each reuse (6 points of wear per flight).
- **Pad error changes none of it.** The value fell by exactly $3,819.79 per flight and the rebuild price rose by exactly $4,297 per flight, while pad error ranged 319–540 km and peak g ranged 4.97–8.29. There is no pad-error, touchdown-speed or load term left to fit.
- **No refurbishment fee.** No receipt or doc charges one. Wear is the only cost of reuse.
- **Reuse was never refused.** Six builds, 8–16 ticks after each landing, each returned "reused matched landed Stage-1 booster core".
- **Unverified:** we have no RTLS landing to compare. The docs give RTLS no premium; whether the server pays one is **inference** (I believe not: the fit leaves no room for one).

### 2. What have our seven recoveries been worth, and what did each cost?

- **Worth: about $406,000 in total.** Six cores were consumed by the next rebuild and saved $365,268 of cash against the full lifter price of $179,180 (**inference**, see Evidence). The seventh sits in NEV today at $40,744.48, which is 3.4% of our $1,193,570 NEV (leaderboard, tick 2367).
- **Only one core is ever in stock.** `booster_recovered_count: 7` is a lifetime counter. Each rebuild consumed the stored core, so NEV holds one core, not seven.
- **Cost: $0 cash per recovery.** No fee appears in any receipt. The real cost is performance: Stage 1 separates with about 36–37 t of propellant held back (`S1_RESERVE_T = 37.0`), burns about 27 t of it landing, and touches down with about 9 t unused. At the prices we paid, 37 t of methalox was $7,100–$10,300 per flight, but the tanks are filled to 520 t either way.

| # | Tick | Flight | Lifter | Touchdown m/s | Downrange km (`pad_error`) | Peak Q kPa | Peak g | Burned landing t | Core value after | Used by rebuild (tick, price) | Cash saved vs $179,180 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1367 | flt-37756 | Starter Lifter Mk-I | 0.681 | 539.6 | 56.2 | 7.51 | 35.2 | $63,663.24 | 1375, $107,559 | $71,621 |
| 2 | 1380 | flt-37782 | relaunch-1-lifter | 0.745 | 379.6 | 52.0 | 8.15 | 27.7 | $59,843.45 | 1390, $111,856 | $67,324 |
| 3 | 1396 | flt-37806 | relaunch-2-lifter | 0.714 | 506.2 | 53.1 | 8.22 | 27.7 | $56,023.66 | 1406, $116,153 | $63,027 |
| 4 | 1412 | flt-37819 | relaunch-3-lifter | 0.735 | 384.1 | 51.7 | 4.97 | 27.5 | $52,203.86 | 1422, $120,451 | $58,729 |
| 5 | 1427 | flt-37833 | relaunch-4-lifter | 0.715 | 407.7 | 51.2 | 5.11 | 27.7 | $48,384.06 (fit, not sampled) | 1437, $124,748 | $54,432 |
| 6 | 1443 | flt-37848 | relaunch-5-lifter | 0.697 | 407.2 | 52.5 | 8.29 | 27.4 | $44,564.27 | 1453, $129,045 | $50,135 |
| 7 | 1459 | flt-37866 | relaunch-6-lifter | 0.722 | 318.8 | 52.5 | 7.03 | 27.2 | $40,744.48 | held in stock | — |

All seven are inside every limit with room: touchdown ≤ 0.75 of 3.5 m/s, peak Q ≤ 56.2 of 72 kPa, peak g ≤ 8.29 of 14.5, downrange at least 140 km from either edge of the 20–680 km corridor.

### 3. How much NEV per flight would an accurate landing add?

- **$0.** Inside the ASDS corridor the server pays the same for 319 km as for 540 km (table above). Nothing in the docs or in our data pays for landing closer to the pad.
- **Aiming for the pad would cost NEV, not add it (inference).** RTLS needs a boostback: on flight 7 the booster separated 85.5 km downrange moving 2,010 m/s away from the pad, so it needs roughly 2.4 km/s more than the drone-ship profile, about 8–17 t more Stage 1 reserve. Flight 7 reached orbit with 2.0 t of propellant to spare.
- **And it adds a way to lose the core.** A booster that lands between 1.5 km and 20 km from the pad is in neither zone and is not recovered. That puts the core's $36,900–$40,700 of NEV, or $41,500–$45,800 of rebuild discount, at risk for no gain.
- **What recovery is worth from here.** If we rebuild with the stored core, the lifter costs $133,342 instead of $179,180 (saves $45,838) and the next recovery restocks a core worth $36,925. If we never launch again, the core stays at $40,744.48; it has not decayed in 906 ticks of storage (ticks 1461–2367).

**For the map:** booster accuracy is not a reason to build a flight-script improvement loop. The booster script is doing what the rules reward.

## Evidence

### Rules

| Claim | Source |
| --- | --- |
| Success: Q ≤ 72 kPa, load ≤ 14.5 g, touchdown ≤ 3.5 m/s, RTLS (`pad_error_m` ≤ 1,500 m) **or** ASDS (`downrange_m` 20–680 km) | `/tmp/srdocs/PHYSICS_SPEC.md:146-148` (§4.3); live `$SPACERACE_API_URL/SKILL.md` line 268 (v18.3); live `/v1/schema` `.flight_computer_docs.command_keys_by_phase.booster_landing.success_criteria` |
| `pad_error_m` = "abs(downrange_m) distance from launch pad" | live `/v1/schema` `.flight_computer_docs.telem_keys.pad_error_m` |
| `max_touchdown_speed_ms` is the powered-descent limit (7.5 m/s; 1.2–4.5 on micro-g bodies). The booster limit is the fixed 3.5 m/s above | live `/v1/schema` `.telem_keys.max_touchdown_speed_ms`; live `/SKILL.md` line 274; `/tmp/srdocs/FLIGHT_VM_SPEC.md:51` |
| Recovery needs Stage 1 `reusable: true`, > 0.1 t fuel at `stage_sep`, and a bound `booster_landing` program; no built-in autopilot | live `/SKILL.md` line 268; `PHYSICS_SPEC.md:147` |
| Stored `RecoveredBoosterCore` gives −62% on Stage 1's share of a cash build at an Earth spaceport, "modulated by core wear"; Stage 2 and bus pay full | live `/SKILL.md` line 198; `/tmp/srdocs/ACTIONS_REF.md:155`; live `/v1/schema` `build_assembly` notes |
| NEV includes "Active Fleets, … Recovered Boosters & Secondary Earth Pads" | `PHYSICS_SPEC.md:218` (§6); live `/SKILL.md` line 360 |
| `salvage_value_factor: 0.8` | mission-control `catalog` (tick 978), `body_json.economy.company` |
| No refurbishment action or fee exists | absence in `ACTIONS_REF.md`, live `/v1/schema` actions, and all 123 `action_receipts` |

The only uses of a recovered core in the docs are the rebuild discount and the NEV line. No action sells, transfers or scraps one.

### Where the live docs differ from our local copies

- `$SPACERACE_API_URL/docs/physics`, `/docs/actions`, `/docs/flight-vm`, `/docs/protocol` return a 2,729-byte app shell, not text. I read the rendered pages on the event site (`mntnview-hack.durableintel.com/docs/*`); their booster and NEV lines match `/tmp/srdocs`. `/v1/openapi.json` on the API host is 404.
- The live `/SKILL.md` (v18.3, 412 lines) is longer than `/tmp/srdocs/SKILL.md` (146 lines) and is the only place that says the discount is "modulated by core wear".
- **Pitch default disagrees.** Local `FLIGHT_VM_SPEC.md:58` and `PHYSICS_SPEC.md:105` say an omitted `pitch_deg` in `booster_landing` holds +90°. Live `/SKILL.md` lines 137 and 231 say it defaults to retrograde. Our script always sends `pitch_deg`, so it is unaffected.
- Live `/SKILL.md` line 360 drops "Stowed Kits" from the NEV formula.

### What the server recorded

- **Flights:** mission-control `flights` (7 rows, ticks 1367–1459): all `outcome: success`, `booster_recovered: 1`. Query: `select tick, flight_id, assembly_label, booster_touchdown_ms, booster_pad_error_m, propellant_remaining_t from flights order by tick`.
- **Booster traces:** `stream_packets` where `kind='flight_playback'`, field `booster_telemetry` (64 points each): mass at separation, mass at touchdown, peak `dyn_pressure_pa`, peak `g_load`. Flight 7 `events`: "MECO & Stage 1 separation at 44.1 km (v=2341 m/s, fuel left=36.3t)" and "Stage-1 Booster LANDED on ASDS drone ship (0.7 m/s touchdown)!".
- **Events:** `events` has seven `milestone/launch` rows "… BOOSTER CORE RECOVERED FOR REUSE)!" at ticks 1367, 1380, 1396, 1412, 1427, 1443, 1459.
- **Receipts:** `action_receipts`, seven launch receipts ending "STAGE-1 BOOSTER CORE RECOVERED" and six builds "built 'relaunch-N-lifter' … for $107559 / $111856 / $116153 / $120451 / $124748 / $129045 (reused matched landed Stage-1 booster core)" at ticks 1375, 1390, 1406, 1422, 1437, 1453.
- **Controller:** `docker logs team-controller`: `relaunch-6 -> RECOVERED {'booster_touchdown_ms': 0.7216…, 'booster_pad_error_m': 318815.49…, 'events': []}`; controller DB `log` rows 84, 103, 122 for the earlier ones.
- **Leaderboard, our row** (`leaderboard where me=1`, `score_json`), tick 2367: `booster_recovered_count: 7`, `earth_pads_and_boosters_value: 40744.478`, `asset_salvage_value: 40744.478`, `fleet_value: 0`, `infrastructure_value: 0`, `inventory_value: 26926.90`, `cash: 1125898.55`, `net_economic_value: 1193569.93`. Cash + inventory + boosters = NEV exactly.
- **`asset_salvage_value` is not booster-specific.** It is the sum of fleet, infrastructure and `earth_pads_and_boosters_value` (tick 1388: 239,364.87 + 188,570.30 + 59,843.45 = 487,778.62). It equals the booster figure today only because everything else is gone.

### Core value over time

`earth_pads_and_boosters_value` on our leaderboard row (sampled every ~12 ticks):

| Tick | Recovered count | Value | State |
| --- | --- | --- | --- |
| 1364 | 0 | $0 | before first flight |
| 1376 | 1 | $0 | core 1 consumed by the build at 1375 |
| 1388 | 2 | $59,843.4527 | after flight 2 |
| 1400 | 3 | $56,023.6579 | after flight 3 |
| 1413 | 4 | $52,203.8630 | after flight 4 |
| 1425 | 4 | $0 | consumed by the build at 1422 |
| 1437 | 5 | $0 | consumed by the build at 1437 |
| 1449 | 6 | $44,564.2733 | after flight 6 |
| 1461–2367 | 7 | $40,744.4785 | after flight 7, never consumed |

The first core's value comes from `whoami` at tick 1368: NEV 4,025,998.23 − cash 3,803,729.62 − off-Earth assets 158,605.37 = **$63,663.24**.

### The fit (inference, but it matches every observation)

- Step per flight in value: $3,819.795. Step per flight in rebuild price: $4,297.27. Ratio 0.8889 = 0.8 / 0.9, that is `salvage_value_factor` over Tanegashima's `manufacturing_cost_mult` (0.9, `whoami.body_json.home_spaceport`).
- So both come from one credit: `C(n) = 0.62 × Stage 1 import cost × (1 − 0.06 × (n − 1))`, with `C(1) = $79,579.05`. NEV value = 0.8 × C. Build discount = 0.9 × C. Stage 1 import cost = $128,353.
- Full lifter price at Tanegashima = **$179,180**. Two independent routes agree: (a) the six receipts bracket it to $179,179.84–$179,180.11; (b) the starting lifter was appraised at $159,271.12 (`leaderboard` tick 202), and 159,271.12 / 0.8 × 0.9 = $179,180.01. We never paid full price, so this is not directly observed.
- Predicted rebuild prices 107,558.86 / 111,856.12 / 116,153.39 / 120,450.66 / 124,747.93 / 129,045.20 against receipts 107,559 / 111,856 / 116,153 / 120,451 / 124,748 / 129,045.
- The line reaches zero after flight 17. What happens past that is unknown.

### What the script aims for

- `team-sample/flight_sw/booster_asds_v1.py:4-5`: "Lands on the drone ship: any touchdown with downrange_m in [20 km, 680 km] at <= 3.5 m/s counts as ASDS, so no boostback burn is needed". It never reads `pad_error_m` or `downrange_m`; it flies retrograde, does a 3-engine entry burn and a 1-engine landing burn to 0.8 m/s (lines 27–35, 54–91).
- `team-sample/flight_sw/ascent_v1.py:29,33,70-75`: Stage 1 separates at `S1_RESERVE_T = 37.0` t, or earlier if the ballistic impact point would pass `IMPACT_MAX_M = 540000` m. That is the only downrange control, and flight 1 (no payload) landed at 539.6 km because of it.
- The live controller runs `config/match.toml` (`CONTROLLER_CONFIG`, `docker inspect`), which sets `booster_script = "flight_sw/booster_asds_v1.py"` (line 11). The bound program is `booster-d482e8b8` (gnc-37755).
- So a pad error of hundreds of km is by design.

### RTLS estimate (inference)

Flight 7 booster trace, first point: 44.1 km up, 85.5 km downrange, `v_tangential` 2,298.6 m/s against 288.6 m/s of pad rotation along our azimuth, so 2,010 m/s away from the pad; mass 67.9 t of which 36.3 t fuel, so dry mass 31.6 t. The drone-ship profile burned 27.15 t and landed with about 9.1 t. Reversing 2,010 m/s and flying back needs about 2.4 km/s before the landing burn. At a vacuum exhaust velocity near 3.5 km/s that is 44 t with no margin and about 53 t with today's margin. None of this is qualified in the twin or on the stand.

## Found on the way

- **The controller thinks the discount does not exist.** `team-sample/controller/missions.py:590,614` look for the text "recovered booster" in the build receipt. The live receipt says "reused matched landed Stage-1 booster core", so the match fails, and the live controller DB has `kv['lifter_nodiscount:bp_starter_lifter_mk1'] = 'true'`. From then on `lifter_cost()` (line 623) prices the next lifter at list ($179,180 if the blueprint's `build_cost_usd` is the import cost) instead of $133,342, about $45,800 too high. That feeds the relaunch affordability gate (`policy.py:88,352,563`) and RFP bid costing (`policy.py:429-430,526`). `booster_stock()` also never decrements. Not changed; it is the controller owner's call.
- **Flight 7 was thin.** It reached orbit at T+664 s with 2.0 t left and Δv 10,501 m/s; flights 2–6 took about 560 s with about 8 t left and Δv about 9,650 m/s. Same scripts, same payload. Cause not investigated.
- **Rivals' booster values are hidden.** Public rows show `booster_recovered_count` (Bluehats 22, deepkang 14, Hyperion 10, thecompany 9) but `earth_pads_and_boosters_value` is redacted to 0, so no rival RTLS sample is available.

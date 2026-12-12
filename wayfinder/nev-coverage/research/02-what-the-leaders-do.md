# 02 — What are the leaders doing that we aren't?

Read at ticks 2343–2415 (mission-control) plus one fresh `/v1/leaderboard` (tick 2382) and one fresh `/v1/catalog` (tick 2396). Public data only. Every statement about what a rival *is doing* is an **inference**; the numbers behind it are observed and cited.

## Answers

### 1. What do the top five by NEV appear to be doing?

The board is not a ladder. It is one real leader, one late entrant, and a block of companies that never acted (fresh `/v1/leaderboard`, tick 2382, 64 rows):

| Rank | Company | NEV | Off-Earth assets | What they appear to do |
| --- | --- | --- | --- | --- |
| 1 | Banjo Aeronautics (co-36927) | $27,074,532 | $3,332,701 | **Inference:** runs a fleet of orbital compute satellites and takes most of the world's `orbital_compute` export revenue. Also sells a data terminal; that is a side business. |
| 2 | plantastic (co-38337) | $4,169,068 | $192,401 | **Inference:** one working compute satellite, launched around tick 2240, earning about $1,530/tick. |
| 3–17 | 15 companies tied (teamx, Kaxim LLC, Orbital Foundry ×2, Aget, Drillers, Kolo, uzay ×2, …) | $4,159,271 each | $0 | Nothing. `earth_orbit_achieved: false`, NEV unchanged since tick 197. $4,159,271 is the untouched starting position ($4M cash + $159,271 of starting Earth assets). |

So "top five" is Banjo, plantastic, and three idle companies. Doing nothing currently beats 47 of 64 companies, including us (rank 62).

The companies below the idle block that are actually gaining NEV (slope over ticks 2150–2355, `leaderboard`):

| Company | NEV (tick 2382) | Recent slope | What they appear to do (inference) |
| --- | --- | --- | --- |
| Banjo (co-36927) | $27.07M | +$23.1k/tick in steady stretches | compute fleet |
| Ad Astra (co-36897), rank 54 | $2.73M | +$7.8k/tick over ticks 2259–2319 | compute fleet rebuilt after tick 2210; reinvesting (NEV −$513k at tick 2403 while assets rose) |
| Bluehats (co-36899), rank 57 | $2.28M | +$3.9k/tick | power beaming (their public utilities are labelled `orbital_power_beamer_2`, `ff_power_beamer_3`) plus a lunar-orbit shipyard; 22 boosters recovered |
| plantastic (co-38337) | $4.17M | +$1.5k/tick | one compute satellite |
| deepkang (co-36905), rank 44 | $3.78M | +$1.4k/tick | reusable Starter Lifter flights (14 boosters recovered), a public shipyard at `leo_return`, GNC licences |

Everyone selling software licences, pads, ads or intel on `/v1/p2p/listings` and comms earns little from it: the largest public `utility_revenue` is $20,510 (BnL Corp.), and Banjo shows `contracts_completed: 2`. No RFP has a recorded winner (`rfps.winner_company_id` is null in all 2,041 rows).

### 2. How large is the gap and how fast is it changing?

| Against | Gap at tick 2382 | Trend |
| --- | --- | --- |
| Banjo (rank 1) | $25.88M | Widening by about $23k/tick. It was $9.9M at tick 1304, $22.2M at tick 1605, $22.0M at tick 2006. |
| Idle baseline $4,159,271 (ranks 3–17) | $2,965,794 | Constant; we drift down about $4/tick (1,193,629 at tick 2343 → 1,193,309 at tick 2415). |
| plantastic (rank 2) | $2.98M | Widening by about $1.5k/tick. |

Our own curve: $4.07M at tick 1304 → $3.69M at 1400 → $1.35M at 1605 → $1.19M from tick 1907 on. Rank 29 at tick 202, 62 now.

Closing the gap to the idle baseline needs +$2.97M over the 7,665 ticks left after tick 2415, which is $387/tick on average. That is about a quarter of what plantastic's single satellite earns. Catching Banjo is out of reach: if Banjo holds $20k/tick it ends near $180M (inference, straight-line).

### 3. Which of their moves are open to us from Tanegashima with about $1.1M?

| Move | Open to us? | Why |
| --- | --- | --- |
| **Compute satellite at `leo_return`** (Banjo, plantastic, Ad Astra) | **Yes.** This is the one move with evidence it pays. | `leo_return` is 51.64°; from latitude 30.4° that is azimuth 46.0° or 134.0°, both inside our 45–165° corridor. We already flew there six times. One nominal cluster earns 4.5 PFLOP × $342 = about $1,540/tick now. Our all-in cost last time was about $470k per satellite delivered (cash fell $2.8M across six launches, ticks 1320–1500), so cash covers two. |
| Surviving debris at `leo_return` | **Yes, and required.** | All six of our compute buses and seven spent lifters were destroyed there between ticks 1490 and 1730, every one logged as "uncontrolled" or "unautonomous/unpowered". Rivals sell hardened site autonomy that dodges conjunctions for $5,800–$7,500. The docs' own rule is `evade_conjunction` when `collision_risk_pct > 1.2`. |
| Power beaming (Bluehats) | Probably yes, unproven for us. | `beamed_energy` is far from saturated (ratio 0.11 against compute's 1.25) at $447/MWh. Inference from catalog numbers: one 420 kWe `solar_power_transmitter` in LEO yields about 1.5 MWh/tick, about $660/tick. We have never built one. |
| `meo_ring` (55°, collision risk 1.4%) | Inclination yes (azimuth 138.3°); altitude 20,200 km not checked. | Needs a transfer from LEO that our lifter has not done. |
| `leo_freeflyer` (28.5°) | Marginal. | Below our latitude, so a 1.9° plane change (about 250 m/s). Collision risk 40.6%, worse than `leo_return`. |
| `sso_polar`, `leo_equatorial`, `geo_ring` | No. | Our direct inclinations span 30.4°–77.1°. Both LEO shells are also at 100% collision risk. |
| Selling licences, pads, intel, ads | Open, not worth it. | Crowded and cheap; see the revenue figures above. |
| Sitting still | Open by default. | Keeps rank about 62. |

Timing: tools-down at 3:00 PM PST is about tick 5,760 (tick 2231 at 12:33 PM, 2.5 s/tick). A satellite in orbit by tick 2,700 that runs at nominal to tick 10,080 would gross about $11M at today's price (inference, upper bound). Our six buses realised only about 20% of nominal before they died (see Evidence, section E), so the autonomy matters more than the launch count.

## Evidence

### A. Leaderboard shape
- Fresh `GET /v1/leaderboard`, tick 2382, saved on the VM at `/tmp/research-02/lb.json`: 64 rows; 15 have NEV 4,159,271.12 exactly and `earth_orbit_achieved: false`.
- Baseline is the starting position: at tick 202 our NEV was 4,153,404 with cash 3,994,133, a difference of 159,271 (`leaderboard where me=1`). `starting_cash: 4000000` in catalog `.economy.company`.
- Public rows are redacted for rivals: `cash`, `orbital_compute_revenue_usd`, `beamed_power_revenue_usd`, `assembly_count`, `archetype`, `fleet_value` and `infrastructure_value` are 0 or empty for every company but ours (0 of 13,000+ rival rows have non-zero compute revenue; rival cash was visible only up to tick 978). Fields that do carry rival data: `net_economic_value`, `physical_off_earth_assets_value`, `earth_orbit_achieved`, `booster_recovered_count`, `contracts_completed`, `utility_revenue`, `reliability_score`. So the task's premise that compute and beamed revenue can be read per rival does not hold on the live server.

### B. Banjo (co-36927)
Observed (`leaderboard`, `score_json`):
- NEV 4.15M (tick 202) → orbit at tick 513 → low of 2.80M at tick 762 → 4.21M and rank 1 at tick 878 → 8.7M (1123) → 15.2M (1340) → 23.7M (1593) → dip to 21.3M (1654) → 25.2M (1822) → 20.9M (1883) → 27.8M (2343).
- Off-Earth assets: 1.4M (762) → 5.4M (1147–1822) → 1.86M (1883–2162) → 2.5M (2198) → 3.3M (2382).
- From tick 2235 to 2343 assets were flat (2.494M → 2.487M) while NEV rose 2.50M: about $23.1k/tick of pure non-asset gain.
- Only other field changes: `contracts_completed` 0→1 at tick 1376 and 1→2 at tick 2343; `reliability_score` 0.85→0.92. `booster_recovered_count` 0, `rfp_wins` 0, `utility_revenue` 0.

Why compute (inference):
- Only two export sectors have any world supply (`macro_snapshots`, tick 2371): `orbital_compute` 124 PFLOP-tick at $341.5 (about $42k/tick for the whole world) and `beamed_energy` 14.3 MWh at $447 (about $6.4k/tick). `rare_metals` and zero-g manufacturing are at 0. Banjo's $23k/tick exceeds all beamed revenue, so it must be mostly compute.
- Banjo's non-asset gain tracks world compute revenue: ticks 1183–1545 Banjo +$33–38k/tick against world compute $56–62k/tick; ticks 2030–2150 Banjo +$18–19k against $27k; ticks 2210–2331 +$23–24k against $39k (script `/tmp/research-02/b.py`).
- World compute supply fell from 224 to 74 PFLOP between ticks 1753 and 1873, the same window in which Banjo's assets fell from 5.9M to 1.9M.
- $23k/tick at $357 is about 64 PFLOP, or roughly 14 clusters at nominal output.

What they say (`comms`, 11 messages, topic `banjoberg`, ticks 771–2334): an advert for "Banjoberg Terminal", a paid SQL store of every company's public history at $150/query, plus a "Messenger" listing at $100,000. Listings: `survey_intel` $150, `software_license` $100,000. No orders on the book (`orders_seen`). Not contacted; it is a rival-run site.

### C. plantastic (co-38337)
- First seen tick 2090 at the baseline. NEV 4,155,271 (tick 2223) → 3,974,420 (tick 2259) with orbit reached, one booster recovered and assets of $192,962. Net NEV cost of getting one satellite up: about $181k.
- Since then NEV rises 18.2–19.5k per 12 ticks, i.e. $1,520–1,620/tick, with assets flat at $192k: 4,146,297 (2367) → 4,218,118 (2415).
- Matches one `compute_cluster` at nominal: 4.5 PFLOP × $342 = $1,539/tick (PHYSICS_SPEC §5 "compute_cluster"; price from `macro_snapshots`). **Inference.**
- No comms, no listings, no orders.

### D. Others gaining
- Ad Astra (co-36897): NEV 1.99M (tick 2259) → 2.46M (2319); assets 0.33M (2210) → 1.19M (2367). World compute supply rose from 59 to 108 PFLOP between ticks 2201 and 2261, when plantastic added only 4.5. **Inference:** Ad Astra supplied most of that rise.
- Bluehats (co-36899): `public_utilities` shows power at $0.35/kWh at `leo_return` and `leo_freeflyer`, and a shipyard at `llo_depot` ($5,500/t, relay $40/cmd). 22 boosters recovered, `utility_revenue` $15,900 (flat since tick 1425). NEV peaked at 6.12M (rank 2, tick 1738), fell to 1.15M by tick 2054 as assets dropped 3.5M → 1.06M, now 2.3M.
- deepkang (co-36905): 14 boosters recovered; public shipyard at `leo_return` $3,500/t; comms at tick 1987 sells landing GNC "13 of 13 recoveries, $12k".
- Field-wide loss: summed off-Earth assets of all companies went 16.0M (tick 1593) → 5.5M (tick 1895) → 8.2M (tick 2403) (`leaderboard`, sum by tick). **Inference:** a debris cascade hit most operators in that window, us included.

### E. Us
- `telemetry_pulses`: compute revenue 0 (tick 1380) → 49,240 (1440) → 108,946 (1500) → 179,811 (1560) → 203,390 (1620), then flat. Best stretch $1,181/tick with six compute buses up, when the price was about $212; nominal for six clusters would have been about $5.7k/tick. Realised about 20% of nominal (assumes one cluster per bus; not verified here).
- `events`: 13 "KESSLER ORBITAL COLLISION at leo_return" alerts, ticks 1490–1730, covering `relaunch-1..6-lifter`, `asm_starter_lifter_1` and `compute-bus-relaunch-1..6`, each described as "uncontrolled". 380 `subsystem_fault` warnings and 11 `thermal_runaway` alerts in ticks 1369–1610. Our row shows `brownout_ticks: 87`, `overheat_ticks: 142`.
- Our spent lifters stayed in the same shell as our satellites and were themselves shattered into debris (same events).
- `dsn_downlink_cost` on our row is $183,673 and still rising (183,521 at tick 2343), which is the slow drift in question 2.

### F. Feasibility from Tanegashima
- Catalog `.earth_spaceports`: `earth_tanegashima` lat 30.4, azimuth 45–165, manufacturing ×0.90, propellant ×0.95, clear-weather probability 0.74.
- PHYSICS_SPEC §2: `cos(inc) = cos(lat)·sin(az)`; plane change `dv = 2·v_orb·sin(Δi/2)`. Gives 52.4° at azimuth 45, 30.4° at 90, 77.1° at 165.
- Shells (PHYSICS_SPEC §2 table) and current risk (fresh catalog, tick 2396, `/tmp/research-02/catalog_now.json`):

| Shell | Inclination | Direct from Tanegashima | Collision risk | Debris |
| --- | --- | --- | --- | --- |
| `leo_return` | 51.64° | yes (az 46.0 or 134.0) | 20.5% | 0.0 t |
| `leo_freeflyer` | 28.5° | 1.9° plane change | 40.6% | 14.3 t |
| `meo_ring` | 55.0° | yes in plane (az 138.3) | 1.4% | 0.4 t |
| `sso_polar` | 97.6° | no (20.5° change) | 100% | 83.0 t |
| `leo_equatorial` | 2.5° | no | 100% | 32.6 t |
| `geo_ring` | 0.2° | no | 5.3% | 2.7 t |

- Module import costs (catalog `.modules`): `compute_cluster` $72,000 (180 kW draw, 176 kW heat), `frame_orbital` $34,000, `solar_array` $15,000 (120 kW), `battery_bank` $16,000, `radiator` $9,000 (180 kW), `solar_power_transmitter` $68,000 (420 kWe). A one-cluster satellite with three arrays, a battery and two radiators is about $185k of modules before launch (ancientscience lists exactly that layout at 11.9 t as blueprint bp-37404).
- Compute price curve (PHYSICS_SPEC §6): `P = 620 / (1 + 0.65·Q/Q_cap)`. At Q 123.3 and Q_cap 99.0 the price is $342.6 (matches the live figure). One more cluster moves it to about $337. Q_cap rises toward about 128 by match end, which lifts the price if supply holds.
- Hardened autonomy on sale (`listings`): ancientscience edge-38218 $7,000 ("dodge every conjunction"), Starbound edge-37321 $5,800 ("debris dodging … does not stop debris"), Team Kevin edge-37379 $7,500. Starbound's own text says its repaired satellites were "all later lost", so a licence is not a guarantee.
- Credit is available (`draw_credit`, $2.5M ceiling post-orbit, 2% fee, 0.015%/tick; ACTIONS_REF §4.6) but debt is subtracted from NEV.

## Not verified
- Which shell Banjo, plantastic or Ad Astra operate in, and their home pads: not public.
- That each of our compute buses carried one cluster.
- Beaming yield per transmitter: computed from catalog and PHYSICS_SPEC §5 coupling factors, never flown by us.
- Whether `leo_return` risk of 20.5% is survivable with evasion: no public survival data per shell.
- `trades` is empty in mission-control (0 rows), so no trade tape was available.

## Doc disagreements
- Local docs and Banjo's adverts say the server forgets after 16 ticks; the live catalog reports `dsn_window_ticks: 32` and the orderbook reports `buffer_evicted_before_tick` 32 ticks back. Live server wins.

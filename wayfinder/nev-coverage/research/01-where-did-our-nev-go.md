# Where did our NEV go?

Ticket: [01-where-did-our-nev-go](../issues/01-where-did-our-nev-go.md). Company co-36926, home pad `earth_tanegashima`.
Numbers are from mission-control on the team VM, last read at tick 2632 unless a tick is given. Nothing was pulled from the metered endpoints.

## Answers

### 1. Which spends, losses, wrecks, sales and fees account for the drop from $4M?

NEV at tick 2632 is $1,192,229: cash $1,124,558, one recovered booster $40,744, salvage stockpile $26,927, no debt, no escrow. That is $2,807,771 below $4M.

| Item | Cash effect | Left in NEV | Net NEV effect |
|---|---:|---:|---:|
| Propellant, 7 launches (LOX, LCH4, LH2) | −876,391 | 0 | −876,391 |
| 6 lifter rebuilds (`relaunch-1..6-lifter`) | −709,812 | 40,744 (one booster) | −669,068 |
| 6 compute-bus payload kits at $216,900 | −1,301,400 | 26,927 (salvage from all 13 wrecks) | −1,274,473 |
| `dsn_downlink_cost` (data fees) | −184,920 | 0 | −184,920 |
| Test stands: 1 flight ($2,000) and 5 autonomy ($750 each) | −5,750 | 0 | −5,750 |
| Small charges not itemised by the server | −560 | 0 | −560 |
| Orbital compute revenue, ticks 1382 to 1617 | +203,390 | | +203,390 |
| Sales | 0 | | 0 |
| **Total** | **−2,875,443** | **67,671** | **−2,807,772** |

- **Residual:** $1.5 between this ledger and actual cash, which is rounding in the receipt summaries.
- **No sales cleared.** Two sell-salvage plans posted orders at `leo_return`; both expired with no bids.
- **No debt, penalties, escrow, contract or RFP money** at any point.
- **The starter lifter is not in the table** because it was issued free. It was appraised at $159,271 while it sat on the pad (NEV $4,154,030 at tick 197) and is now gone, so the fall from peak NEV is $2,961,801.

### 2. What happened to our assets between ticks 1503 and 2231?

Every off-Earth asset was destroyed. NEV fell $1,183,704 (whoami: $2,377,375 to $1,193,671) while cash rose $18,064.

| Component | Tick 1509 | Tick 2235 | Change |
|---|---:|---:|---:|
| `infrastructure_value` (6 compute buses) | 939,050 | 0 | −939,050 |
| `fleet_value` (7 spent lifter upper stages) | 266,960 | 0 | −266,960 |
| `inventory_value` (salvage at `leo_return`) | 2,071 | 26,927 | +24,856 |
| `earth_pads_and_boosters_value` | 40,744 | 40,744 | 0 |
| Cash | 1,114,894 | 1,126,000 | +11,106 |

- **Spent upper stages (fleet).** They had no onboard program. Each overheated past 395 K ("CATASTROPHIC THERMAL RUNAWAY", ticks 1477, 1488, 1499, 1500, 1547, 1548, 1551), which drops health to wreck level, and each wreck was then shattered in a "KESSLER ORBITAL COLLISION" (ticks 1490 to 1584). Three were also hit by debris while still alive. `fleet_value` went from $606,045 at tick 1461 to $116 at tick 1557 and $0 at 1569.
- **Compute buses (infrastructure).** Appraisal is linear in health, so the slow health loss cost money long before the wrecks: $1,044,958 at tick 1461 (health 0.79 to 1.00) down to $612,711 at tick 1569 (health 0.35 to 0.73). Buses 1, 4, 5 and 6 then had thermal runaways (ticks 1582, 1584, 1608, 1610); bus 2 reached 409.8 K at tick 1582 and bus 3 decayed to 0.05 health at tick 1605 while cool (271 to 273 K). All six were shattered between ticks 1588 and 1730.
- **Cash stayed flat** because compute revenue (+$92,928 from tick 1503) was offset by data fees (about −$72,300), three autonomy stand runs (−$2,250) and $350 of small charges.
- **The three teammate fixes did not save anything:** `coolant-fix-1` (tick 1506), `thermal-fix-1` (tick 1538) and `save-buses-200638` (tick 1606) all uploaded and bound, and the buses still died. `thermal-fix-v2-1` failed to compile at tick 1453 and `scrap-bus3-1` failed at tick 1849 because the bus had already shattered at tick 1730.

### 3. What do we hold now, and how is each holding appraised?

The identity `NEV = cash + escrowed_cash + fleet_value + infrastructure_value + inventory_value + earth_pads_and_boosters_value − credit_debt` matches the server's own figure in every one of our leaderboard rows to a fraction of a cent.

| Holding | Detail | Appraised |
|---|---|---:|
| Cash | tick 2632 | 1,124,558 at 1.00x |
| Escrow | none | 0 |
| Credit debt | none (`credit_limit_usd` is not reported) | 0 |
| Assemblies | none: `assemblies` is empty, `assembly_count` 0 | 0 |
| Payload kits | none | 0 |
| Recovered boosters | 1: `bst-37867`, `bp_starter_lifter_mk1`, cost basis $82,146.13, 7 reuses, on Earth | 40,744 |
| Stockpile | salvage at `leo_return`: at least 15.5 t `structural_parts` and 32.4 t `metals` | 26,927 |
| Pads | home pad `pad-co-36926-home`, level 1 | 0 |
| Orders, contracts, RFP wins | none | 0 |

- **Booster:** appraised at 49.6% of cost basis. The value fell $3,819.6 with each reuse (59,843, 56,024, 52,204, then 44,564, 40,744) and has not changed with time since tick 1461.
- **Stockpile:** $2,071.30 was added per shattered assembly (13 × $2,071.30 = $26,926.90), about $560/t. The `leo_return` hub mids were $5,670/t for parts and $2,362.5/t for metals at catalog tick 978, so the appraisal is roughly a sixth of the mid. The inventory itself is redacted in the snapshot because we have no asset at the node; the tonnage is inferred from the sell orders the server accepted.
- **Home pad:** carries no value. `earth_pads_and_boosters_value` was 0 until the first booster recovery, which fits "secondary Earth pads" in the formula.
- **Active assets, while we had them (inferred fits):** a compute bus was worth about $191K × health, which is 0.88 × the $216,900 kit price; a spent lifter stage about $100K × health; a wreck (health ≤ 0.05) a few hundred dollars; a shattered asset $0 plus the $2,071 of salvage.

### 4. Is anything still losing NEV right now, and at what rate per tick?

Yes, one thing: `dsn_downlink_cost` is rising again.

- **Rate:** $5.05/tick on average from tick 2355 to 2632 ($1,400 in 277 ticks), in bursts of about $7/tick. Held to match end that is $37K to $54K.
- **Shape:** charges of $8.42 to $8.52, one or two per tick, in the last four ticks of each 8-tick window. The live tariff is 6 free compact pulls per 8 ticks, then $180/MB; $8.45 is a 47 KB compact snapshot. So something is pulling compact telemetry 10 to 12 times per 8 ticks.
- **Source not found.** No process on the VM calls the metered endpoints: mission-control logged 7 pulls all match, all free, and the controller made one at its restart. The caller is off the VM (inference).
- **Nothing else is moving.** Booster and stockpile values have been constant since ticks 1461 and 1738. The controller's relaunch policy is off (`[relaunch] enabled = false`, 6 of 6 missions used), so it will not spend.

## Evidence

### Sources

- `leaderboard` rows for co-36926 (305 rows, ticks 197 to 2656): `score_json` carries the server's own NEV breakdown for our row. Query: `select tick, score_json from leaderboard where company_id='co-36926' order by tick`.
- `whoami` (ticks 173 to 2581), `telemetry_pulses` (ticks 157 to 2585) for per-tick cash.
- `action_receipts` (123 rows), `events` (441 rows), `triggers`, `assembly_vitals`, `orders_seen`, `book_top`, `dsn_calls`, `catalog`.
- `state_snapshots` id 7 (tick 1966, `/v1/company/state`, full) for holdings.
- Controller DB `/data/controller.db`: `plans`, `plan_steps`, `timeline`, `wf`, `kv`; `docker logs team-controller`; `team-sample/config/match.toml`.
- Teammates' plans in `/root/swarm-hackathon/.local/manual/plan-*.json`.
- Teammate knowledge dump `/tmp/insight-knowledge/README.md` and `post_mortem/` (cited as "the dump").
- Docs: `/tmp/srdocs/PHYSICS_SPEC.md` section 6, `/tmp/srdocs/PROTOCOL_ICD.md` line 89, live `/SKILL.md` lines 79 and 360.

mission-control has no data before tick 157. Cash plus `dsn_downlink_cost` equals $4,000,000.00 at tick 197, so the only spend before then was data fees.

### Time series (leaderboard `score_json`, our row)

| Tick | Cash | Debt | Fleet | Infrastructure | Stockpile | Booster | NEV | Assemblies | DSN to date | Compute revenue to date |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 197 | 3,994,759 | 0 | 159,271 | 0 | 0 | 0 | 4,154,030 | 1 | 5,241 | 0 |
| 301 | 3,991,404 | 0 | 159,271 | 0 | 0 | 0 | 4,150,676 | 1 | 8,596 | 0 |
| 398 | 3,985,290 | 0 | 159,271 | 0 | 0 | 0 | 4,144,561 | 1 | 14,710 | 0 |
| 498 | 3,972,039 | 0 | 159,271 | 0 | 0 | 0 | 4,131,310 | 1 | 25,961 | 0 |
| 598 | 3,962,208 | 0 | 159,271 | 0 | 0 | 0 | 4,121,479 | 1 | 35,792 | 0 |
| 702 | 3,951,379 | 0 | 159,271 | 0 | 0 | 0 | 4,110,650 | 1 | 46,621 | 0 |
| 802 | 3,941,601 | 0 | 159,271 | 0 | 0 | 0 | 4,100,872 | 1 | 54,899 | 0 |
| 898 | 3,936,433 | 0 | 159,271 | 0 | 0 | 0 | 4,095,704 | 1 | 60,067 | 0 |
| 1002 | 3,928,873 | 0 | 159,271 | 0 | 0 | 0 | 4,088,144 | 1 | 67,627 | 0 |
| 1099 | 3,923,846 | 0 | 159,271 | 0 | 0 | 0 | 4,083,118 | 1 | 72,654 | 0 |
| 1195 | 3,916,060 | 0 | 159,271 | 0 | 0 | 0 | 4,075,331 | 1 | 80,440 | 0 |
| 1304 | 3,910,390 | 0 | 159,271 | 0 | 0 | 0 | 4,069,661 | 1 | 86,110 | 0 |
| 1352 | 3,907,866 | 0 | 159,271 | 0 | 0 | 0 | 4,067,137 | 1 | 88,634 | 0 |
| 1376 | 3,585,897 | 0 | 243,775 | 0 | 0 | 0 | 3,829,672 | 2 | 89,893 | 0 |
| 1388 | 3,373,975 | 0 | 239,365 | 188,570 | 0 | 59,843 | 3,861,754 | 3 | 90,929 | 6,014 |
| 1400 | 2,937,363 | 0 | 321,271 | 370,497 | 0 | 56,024 | 3,685,155 | 5 | 91,878 | 16,847 |
| 1413 | 2,485,782 | 0 | 402,603 | 527,457 | 0 | 52,204 | 3,468,045 | 6 | 93,309 | 24,755 |
| 1425 | 2,024,900 | 0 | 476,575 | 703,523 | 0 | 0 | 3,204,998 | 8 | 93,709 | 34,090 |
| 1437 | 1,910,390 | 0 | 541,527 | 700,718 | 0 | 0 | 3,152,635 | 10 | 95,487 | 46,106 |
| 1449 | 1,563,792 | 0 | 515,218 | 872,286 | 0 | 44,564 | 2,995,860 | 11 | 96,991 | 58,249 |
| 1461 | 1,079,209 | 0 | 606,045 | 1,044,958 | 0 | 40,744 | 2,770,957 | 13 | 100,822 | 71,342 |
| 1473 | 1,090,304 | 0 | 595,504 | 1,027,407 | 0 | 40,744 | 2,753,958 | 13 | 103,140 | 84,755 |
| 1485 | 1,098,734 | 0 | 522,297 | 1,012,624 | 0 | 40,744 | 2,674,400 | 13 | 106,631 | 96,677 |
| 1497 | 1,105,342 | 0 | 396,832 | 976,961 | 2,071 | 40,744 | 2,521,951 | 12 | 110,087 | 106,741 |
| 1509 | 1,114,894 | 0 | 266,960 | 939,050 | 2,071 | 40,744 | 2,363,720 | 12 | 113,381 | 119,587 |
| 1521 | 1,134,206 | 0 | 246,812 | 861,517 | 2,071 | 40,744 | 2,285,352 | 12 | 113,917 | 139,435 |
| 1533 | 1,148,183 | 0 | 213,954 | 818,398 | 4,143 | 40,744 | 2,225,422 | 11 | 116,592 | 156,086 |
| 1545 | 1,161,280 | 0 | 199,246 | 768,331 | 4,143 | 40,744 | 2,173,743 | 11 | 117,638 | 170,439 |
| 1557 | 1,164,911 | 0 | 116 | 690,686 | 6,214 | 40,744 | 1,902,671 | 10 | 120,673 | 177,106 |
| 1569 | 1,175,121 | 0 | 0 | 612,711 | 8,285 | 40,744 | 1,836,861 | 9 | 122,649 | 189,291 |
| 1581 | 1,181,932 | 0 | 0 | 476,312 | 12,428 | 40,744 | 1,711,416 | 7 | 126,719 | 200,173 |
| 1593 | 1,182,886 | 0 | 0 | 229,766 | 16,570 | 40,744 | 1,469,966 | 5 | 128,358 | 202,765 |
| 1605 | 1,180,359 | 0 | 0 | 112,439 | 18,642 | 40,744 | 1,352,184 | 4 | 131,384 | 203,264 |
| 1617 | 1,177,349 | 0 | 0 | 708 | 18,642 | 40,744 | 1,237,443 | 4 | 134,380 | 203,390 |
| 1629 | 1,173,842 | 0 | 0 | 708 | 22,784 | 40,744 | 1,238,079 | 2 | 137,886 | 203,390 |
| 1690 | 1,164,037 | 0 | 0 | 331 | 24,856 | 40,744 | 1,229,968 | 1 | 147,692 | 203,390 |
| 1738 | 1,157,392 | 0 | 0 | 0 | 26,927 | 40,744 | 1,225,063 | 0 | 154,337 | 203,390 |
| 1798 | 1,149,158 | 0 | 0 | 0 | 26,927 | 40,744 | 1,216,829 | 0 | 162,570 | 203,390 |
| 1859 | 1,140,132 | 0 | 0 | 0 | 26,927 | 40,744 | 1,207,803 | 0 | 170,847 | 203,390 |
| 1955 | 1,125,436 | 0 | 0 | 0 | 26,927 | 40,744 | 1,193,107 | 0 | 184,043 | 203,390 |
| 1957 | 1,126,009 | 0 | 0 | 0 | 26,927 | 40,744 | 1,193,680 | 0 | 183,470 | 203,390 |
| 2054 | 1,126,009 | 0 | 0 | 0 | 26,927 | 40,744 | 1,193,680 | 0 | 183,470 | 203,390 |
| 2150 | 1,126,009 | 0 | 0 | 0 | 26,927 | 40,744 | 1,193,680 | 0 | 183,470 | 203,390 |
| 2235 | 1,126,000 | 0 | 0 | 0 | 26,927 | 40,744 | 1,193,671 | 0 | 183,479 | 203,390 |
| 2355 | 1,125,958 | 0 | 0 | 0 | 26,927 | 40,744 | 1,193,629 | 0 | 183,521 | 203,390 |
| 2451 | 1,125,561 | 0 | 0 | 0 | 26,927 | 40,744 | 1,193,232 | 0 | 183,918 | 203,390 |
| 2572 | 1,124,996 | 0 | 0 | 0 | 26,927 | 40,744 | 1,192,668 | 0 | 184,482 | 203,390 |
| 2632 | 1,124,558 | 0 | 0 | 0 | 26,927 | 40,744 | 1,192,229 | 0 | 184,920 | 203,390 |

Other counters in the same row at tick 2632: `brownout_ticks` 87, `overheat_ticks` 142, `rud_count` 0, `reliability_score` 0.85, `penalties` 0, `booster_recovered_count` 7, rank 64 of 66 at tick 2656.

Three phases:

1. **Ticks 0 to 1361: idle.** No actions. The only change is data fees, $32 to $108 per tick ($88,634 by tick 1352). The controller first booted against the live server at tick 1361 with cash $3,907,445 (`kv.bootstrap`).
2. **Ticks 1365 to 1462: build-out.** The controller flew `first-orbit` and six relaunch missions (`wf` table), spending $2,887,603 in 98 ticks.
3. **Ticks 1461 to 1738: loss of the whole fleet**, then flat.

### Spend ledger (`action_receipts`, summed from the `for $N` in each summary)

| Tick | Launch | Propellant | Lifter build | Kit |
|---:|---|---:|---:|---:|
| 1365 | first-orbit (starter lifter, no payload) | 102,878 | 0 | 0 |
| 1375 to 1378 | relaunch-1 | 110,274 | 107,559 | 216,900 |
| 1390 to 1393 | relaunch-2 | 117,635 | 111,856 | 216,900 |
| 1406 to 1409 | relaunch-3 | 125,004 | 116,153 | 216,900 |
| 1422 to 1425 | relaunch-4 | 132,467 | 120,451 | 216,900 |
| 1437 to 1440 | relaunch-5 | 140,233 | 124,748 | 216,900 |
| 1453 to 1456 | relaunch-6 | 147,900 | 129,045 | 216,900 |
| | **Total** | **876,391** | **709,812** | **1,301,400** |

- **Propellant rose 44% over seven launches** because our own buying moved the price: LOX went from $151/t to $251/t (receipts at ticks 1365 and 1454).
- **Each rebuild cost $4,297 more than the last.** The receipts say "reused matched landed Stage-1 booster core", and the controller still logged "billed full price with a recovered booster in stock" each time (`timeline`, kind `warn`).
- **Kit price** is 0.9 × the modules' `import_cost` (frame_orbital 34,000 + 2 × 72,000 + 3 × 15,000 + 2 × 9,000 = 241,000; Tanegashima `manufacturing_cost_mult` 0.9).
- **Other charges** were found by differencing consecutive leaderboard rows: Δcash − Δrevenue + ΔDSN + receipts. Non-zero only in nine intervals:
  - ticks 473 to 478: $2,000 (flight stand).
  - ticks 717 to 722, 737 to 742, 1847 to 1859: $750 each; ticks 1859 to 1871: $1,500 (autonomy stand). The snapshot's `sandbox_runs` is 6, which matches 1 + 5.
  - ticks 1388 to 1400: $105.09; 1437 to 1449: $104.85; 1533 to 1545: $210.00; 1605 to 1617: $140.00. Each interval holds site-autonomy bind commands. These may be automatic relay fees at $35 per command (inference; no receipt names them).

### Asset by asset (`events`, `assembly_vitals`, `action_receipts`)

| Asset | Cost | In orbit | Wrecked | Shattered |
|---|---:|---:|---|---:|
| `asm_starter_lifter_1` (upper stage) | free | 1367 | 1547, 399.4 K; debris strikes at 1426 and 1532 | 1547 |
| `asm-37768` relaunch-1-lifter | 107,559 | 1380 | 1477, 403.5 K | 1490 |
| `asm-37798` relaunch-2-lifter | 111,856 | 1396 | 1488, 403.2 K | 1525 |
| `asm-37815` relaunch-3-lifter | 116,153 | 1412 | 1499, 404.4 K; strike at 1422 | 1575 |
| `asm-37828` relaunch-4-lifter | 120,451 | 1427 | 1500, 403.6 K | 1564 |
| `asm-37842` relaunch-5-lifter | 124,748 | 1443 | 1548, 400.1 K; strikes at 1446, 1488, 1521 | 1584 |
| `asm-37859` relaunch-6-lifter | 129,045 | 1459 | 1551, 405.2 K | 1572 |
| `asm-37788` compute-bus-relaunch-1 | 216,900 | 1382 | 1582, 420.7 K | 1594 |
| `asm-37809` compute-bus-relaunch-2 | 216,900 | 1398 | 1582, 409.8 K (no runaway event logged) | 1685 |
| `asm-37822` compute-bus-relaunch-3 | 216,900 | 1414 | 1605, health decay at 271 to 273 K | 1730 |
| `asm-37836` compute-bus-relaunch-4 | 216,900 | 1429 | 1584, 402.2 K | 1588 |
| `asm-37851` compute-bus-relaunch-5 | 216,900 | 1445 | 1608, 412.0 K | 1618 |
| `asm-37871` compute-bus-relaunch-6 | 216,900 | 1461 | 1610, 426.2 K | 1621 |

- 380 `subsystem_fault` warnings ran from tick 1369 to 1607: `cryo_ullage`, `coolant_loop`, `avionics_seu` on every lifter stage, and `coolant_loop` then `thermal_bus` on every bus (`events`, grouped by message prefix).
- Bus health fell even when cool. Bus 3 went from 0.14 to 0.05 over ticks 1600 to 1605 at 271 to 273 K with full power (`assembly_vitals`). The dump attributes this to debris wear (INFERRED there); this ticket did not test it.
- Powered buses dodged every conjunction (10 "Conjunction avoided" events); all 6 debris strikes hit unpowered lifter stages.

### Data fees (`dsn_downlink_cost`)

- **Before tick 1957** the charges were about $210 each with one assembly, rising to $581 with thirteen and $285 with none. The fee tracks the compact snapshot's size: $210 for 37.0 KB at tick 950 and $285 for 51.3 KB at tick 1966 are both about $5.6/KB (`state_snapshots` body lengths; per-tick cash deltas in `telemetry_pulses`).
- **The early cadence is a quota signature:** two charges four ticks apart in every 16-tick window (ticks 204/208, 220/224, 236/240 and so on). The local docs give 2 free compact pulls per 16 ticks (`PROTOCOL_ICD.md` line 89), so this is one caller pulling every 4 ticks. From about tick 375 the rate rose to a charge every one to two ticks.
- **The charges stopped at tick 1957**, with a $573 credit (184,042.94 to 183,469.70 between leaderboard ticks 1955 and 1957). That is when the server reset the stream (epoch 7 to 8 at 20:22:05 UTC; `stream_epochs`, controller log) and began reporting `retention_window_ticks: 32`. The live `/SKILL.md` line 79 now gives 6 free compact and 2 free full pulls per 8 ticks, then $180/MB.
- **They did not stop at tick 1864.** After `set_peering_policy` ($0 ceilings, receipt at tick 1864) there were 45 more charges of $282 to $290 through tick 1950, and the total rose from $172,861 (tick 1871) to $184,043 (tick 1955).
- **From tick 1957 to 2355:** $51 in six charges. **From tick 2361:** the pattern in answer 4.

### NEV formula, local docs against the live server

- Local `PHYSICS_SPEC.md` section 6: `NEV = Liquid Cash + Escrowed Cash + Appraised Active Off-Earth Infrastructure (1.10x active; <= 5% health wrecks 0.05x) + Active Fleets, Stowed Kits, Recovered Boosters & Secondary Earth Pads + Conservative Hub Stockpiles - Credit Debt`.
- Live `/SKILL.md` line 360 says the same with two differences: "1.10x active placement value", and "Stowed Kits" is not listed.
- Live `/docs/physics` and `/docs/protocol` returned the web app's HTML shell (2,729 bytes, `text/html`), not the spec, so the live physics page could not be compared. The live `/SKILL.md` is the only live statement of the formula read here.

### Where this disagrees with the dump (`/tmp/insight-knowledge/README.md`)

| Dump claim | Finding here |
|---|---|
| `dsn_downlink_cost` "stopped after `set_peering_policy` with $0 ceilings (tick 1864)"; INFERRED: relay or dish peering fees | It rose another $11.2K after tick 1864, stopped at the server reset at tick 1957, and restarted at tick 2361. The amounts scale with snapshot size under both tariffs, so these are overage charges on compact telemetry pulls. Peering fees may explain the separate $560. |
| "fuel ~$148k per launch" | $147,900 is the seventh launch only. The range is $102,878 to $147,900, mean $125,199. |
| "build cost = import_cost x 1.25 markup x spaceport manufacturing mult" | The kit price is exactly 0.9 × import cost with no 1.25 factor. Lifter builds were not checked. |
| "63 teams" | 66 companies on the leaderboard at tick 2656, none flagged as bots. |

Agreements, spot-checked: 7 launches and 7 boosters recovered; 6 buses; all 13 assets gone by tick 1730; compute revenue $203K; kit $216,900; rebuild $107K to $129K, +$4.3K each; the receipt total of $2,887,603 in `post_mortem/receipts.json` equals the mission-control total.

### Not verified

- What is pulling telemetry. Nothing on the VM does; the organisers' web app or an MCP client using the team token are candidates (inference).
- The tonnage and mix of the `leo_return` stockpile, and whether it persists with no asset at the node.
- The exact appraisal coefficients for buses, lifter stages, the booster and the stockpile. The figures above are fits to the leaderboard series.
- The cause of the $560 in small charges.
- Why bus health decayed while cool.

### Also seen

- `docker logs agent-ops` shows repeated FastAPI tracebacks in the 40 minutes before 20:50 UTC. Not investigated; outside this ticket.

## Questions this raises

1. Who is pulling `/v1/company/telemetry` 10 to 12 times per 8 ticks with our token, and can it be stopped or slowed to 6 per 8 ticks?
2. Is the salvage at `leo_return` worth more sold than held? It is appraised at $26,927; the posted asks totalled $248,810 and drew no bids.
3. Would the starter lifter have been worth more left on the pad? It was appraised at $159,271 there, and the idle teams sit near $4.16M.

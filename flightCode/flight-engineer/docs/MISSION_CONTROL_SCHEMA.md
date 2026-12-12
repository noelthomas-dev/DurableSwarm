## Database schema

Full DDL: [`backend/mission_control/schema.sql`](backend/mission_control/schema.sql). All timestamps are unix seconds (`*_at`). `tick` is the game tick.

**Stream (push) tables**, all keyed by `(stream_epoch, seq)`:

| Table | One row per | Key columns |
|---|---|---|
| `stream_packets` | every packet (raw) | `kind`, `tick`, `payload_json` (the packet `data`), `source` ws/http_backfill, `received_at` |
| `stream_cursor` | singleton | `stream_epoch`, `last_seq` (highest contiguous) |
| `stream_epochs` | epoch seen | `previous_epoch`, `previous_last_seq`, `hello_json` |
| `stream_gaps` | detected gap | `from_seq..to_seq`, `reason` (seq_jump / stream_lagged / buffer_evicted), `recovered_count`, `unrecoverable` |
| `telemetry_pulses` | telemetry_pulse | cash, credit_debt, revenues, home weather (`wx_*`), in_transit_count, command_queue_len |
| `assembly_vitals` | assembly per pulse (+`assembly_id`) | link_tier, health, battery_kwh, fuel_t, power_ratio, bus_temp_k, has_fault (high-gain); alive, health_bucket, power_ok, fault_flag (beacon); status, next_pass_tick; `extra_json` |
| `action_receipts` | action_receipt | ok, summary, created_id, action_kind, command_id, target_node, execute_tick |
| `commands_queued` | command_queued | command_id, target_node, queued_for_pass_tick, execute_tick |
| `flights` | flight_playback | phase, outcome, diagnostic, apsides, peaks (Q, Mach, g, heat), Δv, propellant, booster_*, `events_json` |
| `flight_trace` | 0.5 s sample (`flight_seq`, `track` main/booster, `i`) | t, alt_m, downrange_m, v_radial/tangential, speed, mass_t, q_pa, mach, g_load, heat, throttle, pitch_deg, stage_idx, stage_fuel_t |
| `order_fills` | order_fill | fill_id, node, commodity, buyer/seller, price, quantity, `our_side` |
| `events` | event | severity, category, message |
| `dms` | dm_received | sender_id, recipient_id, topic, body |
| `geoscans` / `geoscan_cells` | recon_geoscan / cell (`idx`) | body, pass kbps / lat, lon, grades_json, slope, boulder_hazard, sun mask, noise |
| `assay_discoveries` | assay_discovery | node_id, survey_level, revealed_deposits_json, quirk |

**Polled time series**: `whoami`, `leaderboard`, `health_snapshots`, `macro_snapshots`, `macro_curves` (`implied_q_world = (p_base/price − 1)·q_cap/elasticity`, `saturation = implied_q_world/q_cap`), `macro_commodity_prices`, `orderbook_snapshots`, `book_top`, `orders_seen`, `trades`, `rfps` (latest state), `rfp_history` (row on status / bid_count / my_bid change), `consortiums`, `public_utilities`, `listings` + `listing_history`, `contracts` + `contract_history`, `comms`, `poll_raw`, `poll_status`.

**Static**: `catalog` (full body) + `catalog_spaceports`, `catalog_modules`, `catalog_commodities`, `catalog_nodes`.

**Metered**: `dsn_calls`, `state_snapshots` (full cold-recovery bodies).

**Bus and misc**: `triggers`, `kv` (`whoami`, `server_health`, `event_info`, `ingestor_health` refreshed every second, `last_hello`).

**Views**: `v_now` (current tick + epoch), `v_our_fleet_status`, `v_rfp_deadline`, `v_implied_world_supply`, `v_leaderboard_latest`, `v_rival_activity` (NEV slope over 60 ticks, trades seen, active listings, comms sent).

### Trigger bus (`triggers`)

Consumers keep their own cursor on `triggers.id` (`GET /api/triggers?after_id=N` or SQL). Columns: `tick, created_at, kind, ref, severity, summary, payload_json`.

| kind | emitted when |
|---|---|
| `failed_receipt` | action_receipt ok=false |
| `flight_playback` | any flight (severity warning if the outcome is not a success) |
| `event_warning` | event severity warning/error/critical |
| `event_rfp_award`, `event_contract_settled`, `event_first_orbit`, `event_booster_recovered`, `event_arrived` | those info events |
| `dm_received`, `geoscan_flush`, `assay_discovery` | each packet |
| `assembly_fault`, `weather_change` | fault flag rises; home clearance changes |
| `new_rfp`, `rfp_bid_count_change`, `rfp_status_change` | RFP poll diff ("WE WON" in summary) |
| `new_consortium`, `new_public_utility`, `tariff_change`, `new_listing`, `contract_state_change` | poll diffs |
| `price_move` | macro price moved > 5 % vs ≥ 30 ticks ago (once per 30 ticks per market) |
| `rank_change`, `rival_nev_drop` | top-10 rank change; rival NEV −15 % vs 30-tick max |
| `comms_mention` | public message names our company |
| `epoch_reset`, `epoch_archived`, `stream_gap`, `dsn_skipped`, `ingestor_bootstrap`, `server_paused`/`resumed`, `ingest_parse_error` | ingestor housekeeping |

## Agent-ops mapping

How the table names proposed in `reports/agent-orchestration-spec.md` §2 map to this schema:

| Spec (§2) proposed | Here | Notes |
|---|---|---|
| `stream_packets(stream_epoch, seq, tick, kind, payload_json)` | `stream_packets` | same columns, plus `source` and `received_at`; typed tables per kind as above |
| `macro_snapshots(tick, json)` | `macro_snapshots(tick, fetched_at, body_json)` | plus normalized `macro_curves` |
| `orderbook_snapshots`, `trades` | `orderbook_snapshots`, `trades` (dedup by trade id), `book_top`, `orders_seen` | |
| `rfps`, `rfp_history(tick, rfp_id, bid_count)` | `rfps`, `rfp_history(tick, rfp_id, status, bid_count, my_bid_json)` | history rows on change only |
| `listings` | `listings` + `listing_history` | |
| `contracts` | `contracts` + `contract_history` | |
| `comms` | `comms` (dedup by msg id) | DMs are in `dms` (stream) |
| `leaderboard(tick, company_id, nev, ...)` | `leaderboard(tick, company_id, nev, rank, ...)` | |
| `whoami` | `whoami` | |
| `catalog` | `catalog` + 4 typed tables | |
| derived `implied_world_supply` | view `v_implied_world_supply` | formula from docs_physics §6 |
| derived `rfp_deadline_view` | view `v_rfp_deadline` (`ticks_to_bid_deadline`, `ticks_to_delivery_deadline`) | capability match left to the agent |
| derived `rival_activity` | view `v_rival_activity` | |
| derived `our_fleet_status` | view `v_our_fleet_status` | |
| §7 `trigger(kind, ref)` rows | `triggers` | kinds above cover every §3 trigger except Lambert windows (no worker yet) |

Monitor-agent inputs per role:
- **market_analyst**: `macro_curves`, `v_implied_world_supply`, `book_top`, `trades`, `order_fills`; triggers `price_move`.
- **contracts_scout**: `v_rfp_deadline`, `rfp_history`, `listings`, `consortiums`, `contracts`; triggers `new_rfp`, `rfp_*`, `new_consortium`, `contract_state_change`.
- **flight_ops_watcher**: `flights`, `flight_trace`, `action_receipts`, `events`, `telemetry_pulses.wx_*`, `v_our_fleet_status`; triggers `failed_receipt`, `flight_playback`, `event_warning`, `weather_change`, `assembly_fault`.
- **competitor_intel**: `leaderboard`, `v_rival_activity`, `comms`, `trades`, `public_utilities`; triggers `rank_change`, `rival_nev_drop`, `new_public_utility`, `tariff_change`.
- **survey_analyst**: `geoscan_cells`, `assay_discoveries`.
- **negotiator_comms**: `dms`, `comms`, `contracts`.
- **crash_diagnostician**: `flights` + `flight_trace` + `stream_packets.payload_json`.

Agents never need `/v1/company/state`. The latest metered snapshot is in `state_snapshots`.


-- mission-control SQLite schema (WAL). Documented table-by-table in README.md "Database schema".
-- Conventions: stream rows are keyed by (stream_epoch, seq) exactly as docs_protocol s4 requires;
-- polled rows carry the game `tick` they were observed at and `fetched_at` (unix seconds, float).
-- Every typed stream table keeps the full packet in stream_packets.payload_json as well.

PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

-- ============ stream plane (WS /ws/company/stream + GET /v1/company/stream) ============

CREATE TABLE IF NOT EXISTS stream_cursor (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  stream_epoch INTEGER NOT NULL,
  last_seq INTEGER NOT NULL,          -- highest seq persisted contiguously in stream_epoch
  updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS stream_packets (
  stream_epoch INTEGER NOT NULL,
  seq INTEGER NOT NULL,
  tick INTEGER NOT NULL,
  kind TEXT NOT NULL,
  payload_json TEXT NOT NULL,         -- the packet's `data` object, verbatim
  source TEXT NOT NULL,               -- 'ws' | 'http_backfill'
  received_at REAL NOT NULL,
  PRIMARY KEY (stream_epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_packets_kind_tick ON stream_packets (kind, tick DESC);
CREATE INDEX IF NOT EXISTS idx_packets_tick ON stream_packets (tick DESC);

CREATE TABLE IF NOT EXISTS stream_epochs (
  stream_epoch INTEGER PRIMARY KEY,
  first_seen_at REAL NOT NULL,
  previous_epoch INTEGER,
  previous_last_seq INTEGER,
  hello_json TEXT NOT NULL            -- first hello frame seen in this epoch
);

CREATE TABLE IF NOT EXISTS stream_gaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  stream_epoch INTEGER NOT NULL,
  from_seq INTEGER NOT NULL,          -- first missing seq (inclusive)
  to_seq INTEGER NOT NULL,            -- last missing seq (inclusive)
  reason TEXT NOT NULL,               -- seq_jump | stream_lagged | buffer_evicted | reconnect
  detected_at REAL NOT NULL,
  detected_tick INTEGER,
  recovered_count INTEGER NOT NULL DEFAULT 0,  -- packets recovered by HTTP backfill
  unrecoverable INTEGER NOT NULL DEFAULT 0     -- 1 = evicted from the 16-tick ring, gone for good
);

-- 1 row per telemetry_pulse (every tick)
CREATE TABLE IF NOT EXISTS telemetry_pulses (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  cash REAL, credit_debt REAL, beamed_power_revenue_usd REAL, orbital_compute_revenue_usd REAL,
  home_spaceport_id TEXT,
  wx_clearance TEXT, wx_wind_shear_ms REAL, wx_cloud_cover REAL, wx_lightning_risk REAL, wx_next_clear_eta_ticks INTEGER,
  in_transit_count INTEGER, command_queue_len INTEGER, assembly_count INTEGER,
  PRIMARY KEY (stream_epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_pulses_tick ON telemetry_pulses (tick DESC);

-- 1 row per assembly per telemetry_pulse. Columns are tier-dependent (docs_protocol s5.3):
-- high_gain_pass: health/battery/fuel/power/temp/fault; low_rate_beacon: alive/health_bucket/power_ok/fault_flag;
-- occluded_blackout: status only. Unknown extra fields land in extra_json.
CREATE TABLE IF NOT EXISTS assembly_vitals (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  assembly_id TEXT NOT NULL, label TEXT, blueprint_id TEXT, node_id TEXT, in_transit INTEGER, link_tier TEXT,
  health REAL, battery_kwh REAL, fuel_t REAL, power_ratio REAL, bus_temp_k REAL, has_fault INTEGER,
  alive INTEGER, health_bucket TEXT, power_ok INTEGER, fault_flag INTEGER,
  status TEXT, next_pass_tick INTEGER, stage_idx INTEGER, extra_json TEXT,
  PRIMARY KEY (stream_epoch, seq, assembly_id)
);
CREATE INDEX IF NOT EXISTS idx_vitals_asm_tick ON assembly_vitals (assembly_id, tick DESC);

CREATE TABLE IF NOT EXISTS action_receipts (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  ok INTEGER, summary TEXT, created_id TEXT, action_kind TEXT, idempotency_key TEXT,
  command_id TEXT, target_node TEXT, queued_for_pass_tick INTEGER, execute_tick INTEGER,
  data_json TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_receipts_tick ON action_receipts (tick DESC);

CREATE TABLE IF NOT EXISTS commands_queued (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  command_id TEXT, target_node TEXT, queued_tick INTEGER, queued_for_pass_tick INTEGER, execute_tick INTEGER,
  data_json TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)
);

CREATE TABLE IF NOT EXISTS flights (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  flight_id TEXT, company_id TEXT, assembly_id TEXT, assembly_label TEXT, body_id TEXT,
  from_node TEXT, to_node TEXT, phase TEXT, outcome TEXT, diagnostic TEXT, flight_time_s REAL,
  peak_q_pa REAL, peak_mach REAL, peak_g_load REAL, peak_heat_wm2 REAL,
  achieved_apoapsis_m REAL, achieved_periapsis_m REAL,
  booster_recovered INTEGER, booster_touchdown_ms REAL, booster_pad_error_m REAL,
  delta_v_expended_ms REAL, propellant_used_t REAL, propellant_remaining_t REAL,
  events_json TEXT, trace_points INTEGER, booster_trace_points INTEGER,
  PRIMARY KEY (stream_epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_flights_tick ON flights (tick DESC);

-- flight_playback.telemetry[] (track='main') and .booster_telemetry[] (track='booster'), one row per 0.5 s sample
CREATE TABLE IF NOT EXISTS flight_trace (
  stream_epoch INTEGER NOT NULL, flight_seq INTEGER NOT NULL, track TEXT NOT NULL, i INTEGER NOT NULL,
  t REAL, alt_m REAL, downrange_m REAL, v_radial_ms REAL, v_tangential_ms REAL, speed_ms REAL, mass_t REAL,
  q_pa REAL, mach REAL, g_load REAL, heat_wm2 REAL, throttle REAL, pitch_deg REAL, stage_idx INTEGER, stage_fuel_t REAL,
  extra_json TEXT,
  PRIMARY KEY (stream_epoch, flight_seq, track, i)
);

CREATE TABLE IF NOT EXISTS order_fills (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  fill_id TEXT, node_id TEXT, commodity TEXT, buyer_id TEXT, seller_id TEXT, price REAL, quantity REAL,
  our_side TEXT,                      -- 'buy' | 'sell' | 'both' relative to our company_id
  PRIMARY KEY (stream_epoch, seq)
);

CREATE TABLE IF NOT EXISTS events (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  severity TEXT, category TEXT, message TEXT, company_id TEXT, data_json TEXT NOT NULL,
  PRIMARY KEY (stream_epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_events_tick ON events (tick DESC);

CREATE TABLE IF NOT EXISTS dms (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  dm_id TEXT, sender_id TEXT, recipient_id TEXT, topic TEXT, body TEXT,
  PRIMARY KEY (stream_epoch, seq)
);

CREATE TABLE IF NOT EXISTS geoscans (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  body_id TEXT, pass_bandwidth_kbps REAL, cells_count INTEGER,
  PRIMARY KEY (stream_epoch, seq)
);

CREATE TABLE IF NOT EXISTS geoscan_cells (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, idx INTEGER NOT NULL,
  body_id TEXT, lat_deg REAL, lon_deg REAL, scanned_tick INTEGER, noise_sigma REAL, grades_json TEXT,
  terrain_slope_deg REAL, boulder_hazard REAL, horizon_sun_mask REAL, co2_atm_available INTEGER,
  PRIMARY KEY (stream_epoch, seq, idx)
);
CREATE INDEX IF NOT EXISTS idx_cells_body ON geoscan_cells (body_id, lat_deg, lon_deg);

CREATE TABLE IF NOT EXISTS assay_discoveries (
  stream_epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER NOT NULL,
  node_id TEXT, survey_level INTEGER, direct_survey INTEGER, revealed_deposits_json TEXT, discovered_quirk TEXT,
  PRIMARY KEY (stream_epoch, seq)
);

-- ============ polled free endpoints (time series) ============

CREATE TABLE IF NOT EXISTS poll_status (
  endpoint TEXT PRIMARY KEY, path TEXT, cadence_ticks INTEGER,
  last_tick INTEGER, last_ok_at REAL, last_attempt_at REAL, last_error TEXT,
  ok_count INTEGER NOT NULL DEFAULT 0, error_count INTEGER NOT NULL DEFAULT 0, last_latency_ms REAL
);

-- generic raw store: last response body per endpoint per tick (macro, orderbook, rfps ...)
CREATE TABLE IF NOT EXISTS poll_raw (
  endpoint TEXT NOT NULL, tick INTEGER NOT NULL, fetched_at REAL NOT NULL, body_json TEXT NOT NULL,
  PRIMARY KEY (endpoint, tick)
);

CREATE TABLE IF NOT EXISTS health_snapshots (
  fetched_at REAL PRIMARY KEY, tick INTEGER, tick_ms REAL, sim_speed REAL, paused INTEGER,
  companies INTEGER, stream_epoch INTEGER, world_id TEXT, registration_locked INTEGER, default_match_ticks INTEGER
);

CREATE TABLE IF NOT EXISTS whoami (
  tick INTEGER NOT NULL, fetched_at REAL NOT NULL, company_id TEXT, name TEXT,
  cash_usd REAL, net_economic_value REAL, credit_debt REAL, credit_limit_usd REAL,
  physical_off_earth_assets_value REAL, beamed_power_revenue_usd REAL, orbital_compute_revenue_usd REAL,
  reached_orbit INTEGER, connected INTEGER, stream_latest_seq INTEGER, stream_epoch INTEGER,
  home_spaceport_id TEXT, wx_clearance TEXT, wx_next_clear_eta_ticks INTEGER, body_json TEXT NOT NULL,
  PRIMARY KEY (tick, fetched_at)
);

-- rival NEV over time: one row per company per leaderboard poll
CREATE TABLE IF NOT EXISTS leaderboard (
  tick INTEGER NOT NULL, company_id TEXT NOT NULL, name TEXT, rank INTEGER, is_bot INTEGER, me INTEGER,
  nev REAL, reached_orbit INTEGER, assemblies INTEGER, off_earth_assets REAL,
  cash_usd REAL, credit_debt REAL, score_json TEXT,
  PRIMARY KEY (tick, company_id)
);
CREATE INDEX IF NOT EXISTS idx_lb_company ON leaderboard (company_id, tick);

CREATE TABLE IF NOT EXISTS macro_snapshots (tick INTEGER PRIMARY KEY, fetched_at REAL, body_json TEXT NOT NULL);

-- per demand curve per poll. implied_q_world = (p_base/current_price - 1) * q_cap / elasticity (docs_physics s6);
-- saturation = implied_q_world / q_cap (0 = untouched market, 1 = price at p_base/1.65)
CREATE TABLE IF NOT EXISTS macro_curves (
  tick INTEGER NOT NULL, market TEXT NOT NULL, unit TEXT, p_base REAL, current_price REAL, q_cap REAL,
  elasticity REAL, q_world_last_tick REAL, implied_q_world REAL, saturation REAL,
  PRIMARY KEY (tick, market)
);
CREATE TABLE IF NOT EXISTS macro_commodity_prices (
  tick INTEGER NOT NULL, market TEXT NOT NULL, commodity TEXT NOT NULL, price REAL,
  PRIMARY KEY (tick, market, commodity)
);

CREATE TABLE IF NOT EXISTS orderbook_snapshots (tick INTEGER PRIMARY KEY, fetched_at REAL, body_json TEXT NOT NULL);
-- best bid / ask per (node, commodity) per poll: price-over-time for the P2P book
CREATE TABLE IF NOT EXISTS book_top (
  tick INTEGER NOT NULL, node_id TEXT NOT NULL, commodity TEXT NOT NULL,
  best_bid REAL, bid_qty REAL, best_ask REAL, ask_qty REAL, bid_orders INTEGER, ask_orders INTEGER,
  PRIMARY KEY (tick, node_id, commodity)
);
-- every resting order ever seen (latest state wins)
CREATE TABLE IF NOT EXISTS orders_seen (
  order_id TEXT PRIMARY KEY, company_id TEXT, node_id TEXT, commodity TEXT, side TEXT, limit_price REAL,
  quantity REAL, remaining REAL, placed_tick INTEGER, expires_tick INTEGER,
  first_seen_tick INTEGER, last_seen_tick INTEGER
);
-- public trade tape (orderbook.recent_trades), deduped by trade id
CREATE TABLE IF NOT EXISTS trades (
  trade_id TEXT PRIMARY KEY, tick INTEGER, node_id TEXT, commodity TEXT, buyer_id TEXT, seller_id TEXT,
  price REAL, quantity REAL, first_seen_at REAL
);
CREATE INDEX IF NOT EXISTS idx_trades_tick ON trades (tick DESC);

CREATE TABLE IF NOT EXISTS rfps (
  rfp_id TEXT PRIMARY KEY, kind TEXT, title TEXT, issuer TEXT, node_id TEXT, commodity TEXT, quantity REAL,
  min_kw REAL, sustain_ticks INTEGER, ceiling_usd REAL, min_ask_usd REAL, bond_pct REAL,
  opened_tick INTEGER, bid_deadline_tick INTEGER, delivery_deadline_tick INTEGER, status TEXT,
  winner_company_id TEXT, award_usd REAL, bid_count INTEGER, my_bid_json TEXT,
  first_seen_tick INTEGER, last_seen_tick INTEGER, body_json TEXT
);
-- a row whenever an RFP's status, bid_count or my_bid changes
CREATE TABLE IF NOT EXISTS rfp_history (
  tick INTEGER NOT NULL, rfp_id TEXT NOT NULL, status TEXT, bid_count INTEGER, my_bid_json TEXT,
  PRIMARY KEY (tick, rfp_id)
);
CREATE TABLE IF NOT EXISTS consortiums (
  consortium_id TEXT PRIMARY KEY, status TEXT, first_seen_tick INTEGER, last_seen_tick INTEGER, body_json TEXT
);
CREATE TABLE IF NOT EXISTS public_utilities (
  utility_key TEXT PRIMARY KEY, company_id TEXT, node_id TEXT, kind TEXT, operational INTEGER,
  tariff_json TEXT, first_seen_tick INTEGER, last_seen_tick INTEGER, body_json TEXT
);

CREATE TABLE IF NOT EXISTS listings (
  listing_id TEXT PRIMARY KEY, company_id TEXT, company_name TEXT, service_kind TEXT, node_id TEXT,
  destination_node TEXT, unit_price REAL, capacity REAL, description TEXT, status TEXT, mine INTEGER,
  created_tick INTEGER, first_seen_tick INTEGER, last_seen_tick INTEGER, body_json TEXT
);
CREATE TABLE IF NOT EXISTS listing_history (
  tick INTEGER NOT NULL, listing_id TEXT NOT NULL, unit_price REAL, capacity REAL, status TEXT,
  PRIMARY KEY (tick, listing_id)
);

CREATE TABLE IF NOT EXISTS contracts (
  contract_id TEXT PRIMARY KEY, status TEXT, proposer_id TEXT, counterparty_id TEXT,
  first_seen_tick INTEGER, last_seen_tick INTEGER, body_json TEXT
);
CREATE TABLE IF NOT EXISTS contract_history (
  tick INTEGER NOT NULL, contract_id TEXT NOT NULL, status TEXT, PRIMARY KEY (tick, contract_id)
);

CREATE TABLE IF NOT EXISTS comms (
  msg_id TEXT PRIMARY KEY, tick INTEGER, sender_id TEXT, sender_name TEXT, topic TEXT, body TEXT, first_seen_at REAL
);
CREATE INDEX IF NOT EXISTS idx_comms_tick ON comms (tick DESC);

-- ============ static catalog (GET /v1/catalog once at boot) ============
CREATE TABLE IF NOT EXISTS catalog (
  id INTEGER PRIMARY KEY CHECK (id = 1), fetched_at REAL, tick INTEGER, catalog_version TEXT, body_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog_spaceports (
  id TEXT PRIMARY KEY, name TEXT, region TEXT, archetype TEXT, lat_deg REAL, lon_deg REAL, elevation_m REAL,
  min_azimuth_deg REAL, max_azimuth_deg REAL, manufacturing_cost_mult REAL, propellant_cost_mult REAL,
  base_clear_weather_prob REAL, body_json TEXT
);
CREATE TABLE IF NOT EXISTS catalog_modules (
  kind TEXT PRIMARY KEY, category TEXT, dry_mass_t REAL, power_draw_kw REAL, power_gen_kw REAL,
  build_cost_usd REAL, vacuum_only INTEGER, description TEXT, body_json TEXT
);
CREATE TABLE IF NOT EXISTS catalog_commodities (
  id TEXT PRIMARY KEY, category TEXT, earth_mid_price_usd_per_t REAL, export_curve TEXT,
  export_price_usd_per_t REAL, earth_buyable INTEGER, body_json TEXT
);
CREATE TABLE IF NOT EXISTS catalog_nodes (
  id TEXT PRIMARY KEY, name TEXT, kind TEXT, body_id TEXT, altitude_km REAL, inclination_deg REAL,
  market_hub INTEGER, typical_role TEXT, body_json TEXT
);

-- ============ DSN-metered cold recovery (never polled) ============
CREATE TABLE IF NOT EXISTS dsn_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER, called_at REAL, endpoint TEXT, compact INTEGER,
  within_free_quota INTEGER, reason TEXT, http_status INTEGER
);
CREATE TABLE IF NOT EXISTS state_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER, stream_epoch INTEGER, fetched_at REAL,
  endpoint TEXT, compact INTEGER, reason TEXT, body_json TEXT NOT NULL
);

-- ============ agent-ops hooks ============
-- Trigger bus (agent-orchestration-spec s7): one row per noteworthy change; consumers keep their own cursor on id.
CREATE TABLE IF NOT EXISTS triggers (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER, created_at REAL, kind TEXT NOT NULL, ref TEXT,
  severity TEXT, summary TEXT, payload_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_triggers_kind ON triggers (kind, id);

CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value_json TEXT, updated_at REAL);

-- ============ derived views for monitor agents ============
DROP VIEW IF EXISTS v_now;
CREATE VIEW v_now AS
  SELECT COALESCE(
    (SELECT MAX(tick) FROM telemetry_pulses WHERE stream_epoch = (SELECT stream_epoch FROM stream_cursor WHERE id = 1)),
    (SELECT tick FROM health_snapshots ORDER BY fetched_at DESC LIMIT 1), 0) AS tick,
    (SELECT stream_epoch FROM stream_cursor WHERE id = 1) AS stream_epoch;

DROP VIEW IF EXISTS v_our_fleet_status;
CREATE VIEW v_our_fleet_status AS
  SELECT v.* FROM assembly_vitals v
  JOIN (SELECT stream_epoch, MAX(seq) AS seq FROM telemetry_pulses
        WHERE stream_epoch = (SELECT stream_epoch FROM stream_cursor WHERE id = 1)) last
    ON v.stream_epoch = last.stream_epoch AND v.seq = last.seq;

DROP VIEW IF EXISTS v_rfp_deadline;
CREATE VIEW v_rfp_deadline AS
  SELECT r.rfp_id, r.kind, r.title, r.node_id, r.commodity, r.quantity, r.ceiling_usd, r.min_ask_usd, r.bond_pct,
         r.bid_count, r.my_bid_json, r.status, r.bid_deadline_tick, r.delivery_deadline_tick,
         r.bid_deadline_tick - (SELECT tick FROM v_now) AS ticks_to_bid_deadline,
         r.delivery_deadline_tick - (SELECT tick FROM v_now) AS ticks_to_delivery_deadline
  FROM rfps r WHERE r.status = 'open';

DROP VIEW IF EXISTS v_implied_world_supply;
CREATE VIEW v_implied_world_supply AS
  SELECT tick, market, current_price, p_base, q_cap, implied_q_world, saturation FROM macro_curves;

DROP VIEW IF EXISTS v_leaderboard_latest;
CREATE VIEW v_leaderboard_latest AS
  SELECT * FROM leaderboard WHERE tick = (SELECT MAX(tick) FROM leaderboard);

-- NEV slope per company over the last ~60 ticks of leaderboard polls
DROP VIEW IF EXISTS v_rival_activity;
CREATE VIEW v_rival_activity AS
  WITH lb AS (SELECT * FROM leaderboard WHERE tick >= (SELECT MAX(tick) FROM leaderboard) - 60),
  first AS (SELECT company_id, nev AS nev0, tick AS t0 FROM lb l1
            WHERE tick = (SELECT MIN(tick) FROM lb l2 WHERE l2.company_id = l1.company_id)),
  last AS (SELECT company_id, name, rank, is_bot, me, nev AS nev1, tick AS t1, reached_orbit, assemblies FROM lb l1
           WHERE tick = (SELECT MAX(tick) FROM lb l2 WHERE l2.company_id = l1.company_id))
  SELECT last.company_id, last.name, last.rank, last.is_bot, last.me, last.nev1 AS nev, last.reached_orbit, last.assemblies,
         CASE WHEN last.t1 > first.t0 THEN (last.nev1 - first.nev0) / (last.t1 - first.t0) END AS nev_per_tick,
         (SELECT COUNT(*) FROM trades t WHERE (t.buyer_id = last.company_id OR t.seller_id = last.company_id)) AS trades_seen,
         (SELECT COUNT(*) FROM listings li WHERE li.company_id = last.company_id AND li.status = 'active') AS active_listings,
         (SELECT COUNT(*) FROM comms c WHERE c.sender_id = last.company_id) AS comms_sent,
         last.t1 AS last_seen_tick
  FROM last JOIN first USING (company_id);

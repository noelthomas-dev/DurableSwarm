// Types for the mission-control /api responses (backend/mission_control/api.py) and a fetch helper.
// The backend is ours and versioned with this UI, so responses are trusted at this one boundary.

export type Severity = 'critical' | 'warning' | 'info'
export type Plane = 'discovery' | 'stream' | 'actions' | 'markets' | 'teststand' | 'mcp'

export interface Alert {
  severity: Severity
  key: string
  title: string
  detail: string
  plane: Plane
  tick: number | null
}

export interface Dsn {
  compact_used: number
  compact_free: number
  compact_window_ticks: number
  full_used: number
  full_free: number
  full_window_ticks: number
  total_calls: number
  paid_calls: number
  skipped_to_save_cash: number
  allow_paid: boolean
}

export interface IngestorHealth {
  state: string
  connected: boolean
  connected_since: number | null
  stream_epoch: number | null
  last_seq: number
  server_latest_seq: number | null
  seq_lag: number | null
  last_tick: number | null
  packets_per_sec: number
  last_packet_age_s: number | null
  last_error: string | null
  unrecoverable_gaps: number
  packets_received: number
  inserted: number
  duplicates: number
  gaps_detected: number
  gap_seqs_missing: number
  gap_seqs_recovered: number
  gap_seqs_unrecoverable: number
  backfill_calls: number
  backfill_packets: number
  lagged_frames: number
  reconnects: number
  epoch_resets: number
  hello_frames: number
  dsn: Dsn
  api_url: string
}

export interface Vital {
  stream_epoch: number
  seq: number
  tick: number
  assembly_id: string
  label: string | null
  blueprint_id: string | null
  node_id: string | null
  in_transit: number | null
  link_tier: string | null
  health: number | null
  battery_kwh: number | null
  fuel_t: number | null
  power_ratio: number | null
  bus_temp_k: number | null
  has_fault: number | null
  alive: number | null
  health_bucket: string | null
  power_ok: number | null
  fault_flag: number | null
  status: string | null
  next_pass_tick: number | null
  stage_idx: number | null
}

export interface LogItem {
  stream_epoch: number
  seq: number
  tick: number
  kind: string
  data: Record<string, unknown>
  source?: string
  received_at?: number
}

export interface Weather {
  clearance: string | null
  wind_shear_ms: number | null
  cloud_cover: number | null
  lightning_risk: number | null
  next_clear_eta_ticks: number | null
  spaceport_id: string | null
}

export interface LbRow {
  company_id: string
  name: string
  rank: number
  nev: number | null
  me: number
  is_bot: number
}

export interface Overview {
  links?: { agent_ops?: string }
  tick: number
  stream_epoch: number | null
  match_ticks: number | null
  tick_ms: number | null
  sim_speed: number | null
  paused: boolean | null
  world_id: string | null
  server_tick: number | null
  api_url: string
  company: { id: string | null; name: string | null; home_spaceport_id: string | null }
  cash: number | null
  credit_debt: number | null
  credit_limit: number | null
  nev: number | null
  nev_hist: { tick: number; nev: number }[]
  reached_orbit: boolean | null
  rank: number | null
  companies: number
  beamed_power_revenue_usd: number | null
  orbital_compute_revenue_usd: number | null
  weather: Weather | null
  in_transit_count: number | null
  command_queue_len: number | null
  fleet: Vital[]
  finance: { tick: number; cash: number; credit_debt: number }[]
  leaderboard: LbRow[]
  recent: LogItem[]
  alerts: Alert[]
  ingestor: IngestorHealth
  obligations: { rfp_id: string; title: string; node_id: string; award_usd: number | null; delivery_deadline_tick: number; ticks_left: number }[]
  closing_rfps: { rfp_id: string; title: string; ceiling_usd: number | null; bid_count: number | null; we_bid: number; ticks_to_bid_deadline: number }[]
}

export interface PollStatus {
  endpoint: string
  path: string
  cadence_ticks: number
  last_tick: number | null
  last_ok_at: number | null
  last_attempt_at: number | null
  last_error: string | null
  ok_count: number
  error_count: number
  last_latency_ms: number | null
}

export interface Gap {
  id: number
  stream_epoch: number
  from_seq: number
  to_seq: number
  reason: string
  detected_at: number
  detected_tick: number | null
  recovered_count: number
  unrecoverable: number
}

export interface HealthResp {
  ingestor: IngestorHealth
  polls: PollStatus[]
  bus_subscribers: number
  ingest_enabled: boolean
  poll_enabled: boolean
  server: Record<string, unknown> | null
  db: { path: string; packets: number; size_mb: number }
  gaps: Gap[]
  epochs: { stream_epoch: number; first_seen_at: number; previous_epoch: number | null; previous_last_seq: number | null }[]
}

export interface FleetResp {
  tick: number
  assemblies: Vital[]
  history: Record<string, { tick: number; health: number | null; fuel_t: number | null; battery_kwh: number | null; bus_temp_k: number | null }[]>
  snapshot: {
    tick: number
    fetched_at: number
    endpoint: string
    reason: string
    transits: { transit_id: string; assembly_id: string; from_node: string; to_node: string; depart_tick: number; arrival_tick: number; transfer_mode: string }[] | null
    inventories: Record<string, Record<string, number>> | null
    pads: Record<string, unknown>[] | null
    kits: Record<string, unknown>[] | null
    blueprints: string[]
    flight_programs: { program_id: string; name: string; phase: string; uploaded_tick: number }[] | null
    orders: Record<string, unknown>[] | null
    command_queue: Record<string, unknown>[] | null
  } | null
  commands_queued: { stream_epoch: number; seq: number; tick: number; command_id: string; target_node: string; queued_for_pass_tick: number; execute_tick: number }[]
}

export interface Flight {
  stream_epoch: number
  seq: number
  tick: number
  flight_id: string | null
  company_id: string | null
  assembly_id: string | null
  assembly_label: string | null
  body_id: string | null
  from_node: string | null
  to_node: string | null
  phase: string | null
  outcome: string | null
  diagnostic: string | null
  flight_time_s: number | null
  peak_q_pa: number | null
  peak_mach: number | null
  peak_g_load: number | null
  peak_heat_wm2: number | null
  achieved_apoapsis_m: number | null
  achieved_periapsis_m: number | null
  booster_recovered: number | null
  booster_touchdown_ms: number | null
  booster_pad_error_m: number | null
  delta_v_expended_ms: number | null
  propellant_used_t: number | null
  propellant_remaining_t: number | null
  trace_points: number | null
  booster_trace_points: number | null
}

export interface TracePoint {
  t: number
  alt_m: number | null
  downrange_m: number | null
  v_radial_ms: number | null
  v_tangential_ms: number | null
  speed_ms: number | null
  mass_t: number | null
  q_pa: number | null
  mach: number | null
  g_load: number | null
  heat_wm2: number | null
  throttle: number | null
  pitch_deg: number | null
  stage_idx: number | null
  stage_fuel_t: number | null
}

export interface FlightDetail {
  flight: Flight & { events: string[] }
  trace: TracePoint[]
  booster_trace: TracePoint[]
}

export interface MacroCurve {
  tick: number
  market: string
  unit: string | null
  p_base: number | null
  current_price: number | null
  q_cap: number | null
  elasticity: number | null
  q_world_last_tick: number | null
  implied_q_world: number | null
  saturation: number | null
}

export interface MacroResp {
  tick: number | null
  curves: MacroCurve[]
  series: Record<string, { tick: number; current_price: number; saturation: number | null }[]>
  commodity_prices: { tick: number; market: string; commodity: string; price: number }[]
}

export interface Order {
  order_id: string
  company_id: string
  node_id: string
  commodity: string
  side: 'buy' | 'sell'
  limit_price: number
  quantity: number
  remaining: number
  placed_tick: number
  expires_tick: number
}

export interface Book {
  node_id: string
  commodity: string
  bids: Order[]
  asks: Order[]
  best_bid: number | null
  best_ask: number | null
  spread_pct: number | null
}

export interface OrderbookResp {
  tick: number | null
  books: Book[]
  series: { tick: number; best_bid: number | null; best_ask: number | null }[]
  pairs: { node_id: string; commodity: string; polls: number }[]
}

export interface Trade {
  trade_id?: string
  fill_id?: string
  tick: number
  node_id: string
  commodity: string
  buyer_id: string
  seller_id: string
  price: number
  quantity: number
  our_side?: string | null
}

export interface Rfp {
  rfp_id: string
  kind: string
  title: string
  issuer: string
  node_id: string
  commodity: string | null
  quantity: number | null
  min_kw: number | null
  sustain_ticks: number | null
  ceiling_usd: number | null
  min_ask_usd: number | null
  bond_pct: number | null
  opened_tick: number
  bid_deadline_tick: number | null
  delivery_deadline_tick: number | null
  status: string
  winner_company_id: string | null
  award_usd: number | null
  bid_count: number | null
  my_bid: Record<string, unknown> | null
  ticks_to_bid_deadline: number | null
  ticks_to_delivery_deadline: number | null
  first_seen_tick: number
}

export interface Listing {
  listing_id: string
  company_id: string
  company_name: string
  service_kind: string
  node_id: string
  destination_node: string | null
  unit_price: number | null
  capacity: number | null
  description: string | null
  status: string
  mine: number
  created_tick: number | null
}

export interface ContractsResp {
  tick: number
  company_id: string | null
  rfps: Rfp[]
  rfp_history: { tick: number; rfp_id: string; status: string; bid_count: number }[]
  listings: Listing[]
  contracts: { contract_id: string; status: string; proposer_id: string; counterparty_id: string; first_seen_tick: number; last_seen_tick: number; body: Record<string, unknown> }[]
  consortiums: { consortium_id: string; status: string; first_seen_tick: number; body: Record<string, unknown> }[]
  public_utilities: { utility_key: string; company_id: string; node_id: string; kind: string; operational: number; tariff: Record<string, unknown> }[]
}

export interface LeaderboardResp {
  latest: { tick: number; company_id: string; name: string; rank: number; is_bot: number; me: number; nev: number | null; reached_orbit: number; assemblies: number | null; off_earth_assets: number | null; cash_usd: number | null; credit_debt: number | null }[]
  activity: { company_id: string; nev_per_tick: number | null; trades_seen: number; active_listings: number; comms_sent: number }[]
  series: Record<string, number>[]
  companies: { company_id: string; name: string; is_bot: number; me: number }[]
}

export interface CommsResp {
  public: { msg_id: string; tick: number; sender_id: string; sender_name: string; topic: string; body: string }[]
  dms: { stream_epoch: number; seq: number; tick: number; dm_id: string; sender_id: string; recipient_id: string; topic: string; body: string }[]
  company_id: string | null
}

export interface Cell {
  body_id: string
  lat_deg: number
  lon_deg: number
  scanned_tick: number
  noise_sigma: number | null
  grades: Record<string, number>
  terrain_slope_deg: number | null
  boulder_hazard: number | null
  horizon_sun_mask: number | null
}

export interface SurveysResp {
  cells: Cell[]
  assays: { stream_epoch: number; seq: number; tick: number; node_id: string; survey_level: number; direct_survey: number; revealed_deposits: Record<string, number>; discovered_quirk: string | null }[]
  scans: { stream_epoch: number; seq: number; tick: number; body_id: string; pass_bandwidth_kbps: number; cells_count: number }[]
}

export interface Spaceport {
  id: string
  name: string
  region: string
  archetype: string
  lat_deg: number
  lon_deg: number
  elevation_m: number
  min_azimuth_deg: number
  max_azimuth_deg: number
  manufacturing_cost_mult: number
  propellant_cost_mult: number
  base_clear_weather_prob: number
}

export interface CatalogResp {
  loaded: boolean
  fetched_at?: number
  catalog_version?: string
  spaceports: Spaceport[]
  modules: { kind: string; category: string; dry_mass_t: number; power_draw_kw: number; power_gen_kw: number; heat_rejection_kw: number; vacuum_only: boolean; build_cost_usd: number; description: string; slots?: number }[]
  commodities: { id: string; category: string; earth_mid_price_usd_per_t: number | null; export_curve: string | null; export_price_usd_per_t: number | null; earth_buyable: boolean }[]
  nodes: { id: string; name: string; kind: string; body_id: string; altitude_km: number | null; inclination_deg: number | null; market_hub: boolean; typical_role: string | null }[]
  blueprints: { id: string; name: string; frame: string; stages: { name: string; propellant: string; propellant_mass_t: number; engine_count: number; thrust_per_engine_kn: number; reusable: boolean; dry_mass_t: number; isp_vac_s: number }[] }[]
  recipes: { id: string; name: string; module: string; inputs: Record<string, number>; outputs: Record<string, number>; power_kw: number; requires: string | null; environment: string }[]
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(path, { signal, headers: { Accept: 'application/json' } })
  if (!r.ok) throw new ApiError(r.status, `${path} -> HTTP ${r.status}`)
  // Boundary: our own backend, same repo and version. Trusted shape.
  return (await r.json()) as T
}

# mission-control: Space Race ground segment

Our team's data service and live dashboard for the Space Race match.

- **Ingestor**: WS `/ws/company/stream` → SQLite (WAL), keyed by `(stream_epoch, seq)`. It handles epoch resets, eviction gaps, `stream_lagged`, HTTP backfill and capped reconnect backoff.
- **Pollers**: poll the **free** endpoints only, and keep every response as a time series.
- **Query API + live push** on **:8200**: REST under `/api`, plus WebSocket `/api/live` and SSE `/api/live/sse`.
- **React dashboard** on **:8201**: 11 views that update live without reloading.

agent-ops (workstream F) reads the same database or the API. See [Agent-ops mapping](#agent-ops-mapping).

![overview](docs/screenshots/overview.png)

## Run

Everything is configured by environment. Nothing is hard-coded to one server.

| Env | Default | Meaning |
|---|---|---|
| `SPACERACE_API_URL` | `http://localhost:8100` | Match server (http/https; ws/wss derived) |
| `SPACERACE_API_TOKEN` | — | Team token `sr-...`. If empty, `MC_TOKEN_FILE` is read |
| `MC_TOKEN_FILE` | `data/token` | Written by `register` / `use-token` |
| `SPACERACE_PASSCODE` | — | Event passcode (registration only) |
| `MC_DB_PATH` | `data/mission_control.db` | SQLite WAL database |
| `MC_PORT` / `MC_UI_PORT` | 8200 / 8201 | API port / second listener serving the same app (UI). `MC_UI_PORT=0` disables it |
| `MC_INGEST`, `MC_POLL` | 1, 1 | `0` = read-only API (e.g. a second replica reading the same DB) |
| `MC_ALLOW_PAID_DSN` | 0 | Allow cold-recovery pulls beyond the free DSN quota (costs game $) |
| `MC_POLL_SCALE` | 1.0 | Multiply every poll cadence (in ticks) |
| `MC_AUTO_REGISTER_NAME` | — | Practice only: with no token, `serve` registers this name once and saves the token |
| `MC_STATIC_DIR` | `frontend/dist` | Built UI |
| `AO_UI_URL` | — | agent-ops dashboard link (browser side). Empty: same host as the page, port 8301 |

```bash
make install                      # uv sync + npm ci
make register NAME="Our Team"     # SPACERACE_PASSCODE=... ; writes data/token (refuses to overwrite; --force)
# or: uv run python -m mission_control use-token sr-xxxx   (verifies via whoami, saves)
make dev                          # API+ingestor :8200, Vite UI :8201 (proxies /api), no docker
make serve                        # prod-like: builds UI, one process serves API on 8200 and UI on 8201
make status                       # ingestor health from the running service
make test                         # unit tests (no server needed)
make test-live                    # 30 s at 1 tick/s + 25 s at 10x against SPACERACE_API_URL (resets speed to 1.0)
make screenshots                  # Playwright, every view -> docs/screenshots/
```

**Docker** (root `docker-compose.yml`, service `mission-control`; it reaches the server as `server-impl:8100`):

```bash
cd .. && docker compose up -d --build mission-control
# match day: SPACERACE_API_URL=https://<match> SPACERACE_API_TOKEN=sr-... MC_AUTO_REGISTER_NAME= docker compose up -d mission-control
```

The DB and token live in the `mission-control-data` volume. A restart reuses the token and resumes from the stored cursor.

**Match-day checklist.** One teammate registers once, with `../scripts/bootstrap_team.sh` (writes the token to the root `.env` that compose reads, shared with the team-controller), `make register`, or pass the token they got. Then set `SPACERACE_API_URL` and `SPACERACE_API_TOKEN`, and set `MC_AUTO_REGISTER_NAME` to empty. Open `:8201` and check the **Ingestor** view: state `streaming`, seq lag 0. Do not run `scripts/demo_traffic.py`; it refuses non-local URLs anyway.

**Cross-links with agent-ops.** The top bar has an app switcher (Mission Control | Agent Ops). The Agent Ops item
carries a badge with agent-ops decisions waiting plus cards due in under 60 ticks, and a strip at the top of every view
lists them. The browser polls agent-ops `/api/plans` and `/api/cards` (CORS) every 4 s; see `frontend/src/peer.ts`
(the same file is vendored in agent-ops). Alerts added for the practice lessons: a won RFP is a warning from the award
and critical at <= 60 ticks to its delivery deadline; a forfeited bond (`rfp_default`) stays critical for 120 ticks.
![cross-links](docs/screenshots/cross-links.png)

## How it works

```
match server ── WS /ws/company/stream ──► StreamIngestor ─┐
   │  GET /v1/company/stream (backfill)  ──►              ├─► PacketWriter ─► SQLite WAL ◄── /api/* (readers)
   │  free GETs every N ticks           ──► Pollers ──────┘       │                         ◄── agent-ops
   │  /state, /telemetry (metered)      ──► DsnGuard (cold recovery only)
   └──────────────────────────────────────────────────── Bus ─► WS /api/live, SSE ─► React UI (refetch on topic)
```

### Ingestor state machine (`backend/mission_control/ingestor.py`, per `docs_protocol.txt` §4)

| Situation | What it does |
|---|---|
| connect | `POST /v1/company/ws-ticket` (a fresh ticket every time), then WS `?after_seq=<last contiguous seq>` |
| first `hello` | Adopt the epoch. Start the cursor at the ring floor; history evicted before we existed is not a gap. HTTP backfill. One free compact snapshot |
| `hello` epoch changed, or `latest_seq < ours` | Epoch reset: record it in `stream_epochs`, cursor to 0, backfill from 0, one **full** `/v1/company/state` if free, otherwise compact. If the server restarted seq *without* a new epoch number, the old rows move to a negative archive epoch so `(epoch, seq)` stays unique |
| `hello` floor above our next seq | Unrecoverable eviction gap: row in `stream_gaps`, `stream_gap` trigger, free compact snapshot |
| packet `seq == last+1` | Persist, update typed tables and cursor (one transaction per batch) |
| packet `seq <= last` | Dedupe (`INSERT OR IGNORE`), counted as a duplicate |
| packet `seq > last+1` | Gap: persist it, backfill `GET /v1/company/stream` (loop `has_more`, limit 1000), record recovered vs lost |
| `stream_lagged` | Backfill loop from the cursor |
| disconnect / 20 s silence (unless the server is paused) | Backoff 0.5 → 1 → 2 → 5 s, reconnect |

### DSN metering policy

`/v1/company/state` and `/v1/company/telemetry` are **never polled**. `DsnGuard` pulls at most one snapshot, and only at bootstrap, at an epoch reset, after an unrecoverable gap, or on manual `POST /api/admin/cold-recovery`. Automatic pulls are debounced to one per 16 ticks. It stays inside the free quota (2 compact per 16 ticks, 1 full per 32 ticks) unless `MC_ALLOW_PAID_DSN=1`. Every call is logged in `dsn_calls`, and usage shows in the Ingestor view.

### Pollers (free endpoints only)

| Endpoint | Every | Stored in |
|---|---|---|
| `/v1/health` | 5 ticks (5 s when idle) | `health_snapshots`, kv `server_health` |
| `/v1/company/whoami` | 5 | `whoami` |
| `/v1/leaderboard` (Bearer) | 5 | `leaderboard` (one row per company per poll) |
| `/v1/market/macro` | 5 | `macro_snapshots`, `macro_curves`, `macro_commodity_prices` |
| `/v1/market/orderbook` | 5 | `orderbook_snapshots`, `book_top`, `orders_seen`, `trades` |
| `/v1/rfps` (Bearer) | 5 | `rfps`, `rfp_history`, `consortiums`, `public_utilities` |
| `/v1/comms` | 5 | `comms` |
| `/v1/p2p/listings` | 15 | `listings`, `listing_history` |
| `/v1/p2p/contracts` | 15 | `contracts`, `contract_history` |
| `/v1/event` | 120 | kv `event_info` |
| `/v1/catalog` | once at boot | `catalog`, `catalog_spaceports/modules/commodities/nodes` |

Cadence counts game ticks, taken from the stream or `/v1/health`. A wall-clock floor of 0.8 s per endpoint means a 10x server does not multiply our request rate. That comes to about 1.5 GET/s at real time.

## Query API (`:8200`, also on `:8201`)

| Route | Returns |
|---|---|
| `GET /api/health` | ingestor health (state, epoch, cursor, seq lag, packets/s, last packet age, gaps, DSN usage), poll status, DB size, gaps, epochs |
| `GET /api/overview` | headline numbers, alerts, deadlines (RFPs we won → delivery owed; RFPs closing), fleet, finance series, top-8 leaderboard, recent activity |
| `GET /api/alerts` | computed alerts (stream down/stale, lost gaps, weather, low cash, faults/health/temperature, failed receipts, warning events, failed flights, DMs, delivery owed, defaulted contracts, DSN skipped) |
| `GET /api/series/finance?since_tick=&max_points=` | cash/debt/revenue per tick + NEV per whoami poll |
| `GET /api/fleet` | latest vitals per assembly + history sparklines + last cold-recovery snapshot (transits, inventories, programs) + queued commands |
| `GET /api/flights`, `GET /api/flights/{epoch}/{seq}` | flight list; detail with main + booster 0.5 s traces |
| `GET /api/markets/macro`, `/orderbook?node_id=&commodity=`, `/trades` | curves + saturation series; books grouped by node/commodity + best bid/ask history; public tape + our fills |
| `GET /api/contracts` | RFPs (with ticks to deadlines, our bid), RFP history, listings, contracts, consortiums, public utilities |
| `GET /api/leaderboard` | latest, NEV series per company, rival activity |
| `GET /api/comms`, `/api/log?kinds=&severity=problems&q=`, `/api/surveys`, `/api/catalog` | as named |
| `GET /api/packets?kind=&epoch=&after_seq=` | raw stream packets (cursor paging) |
| `GET /api/triggers?after_id=&kind=` | trigger bus (see below) |
| `GET /api/schema` | every table/view with columns and row counts |
| `POST /api/sql {"sql": "...", "params": [], "limit": 1000}` | **read-only** SQL (single SELECT/WITH, DB opened `mode=ro`) |
| `POST /api/admin/cold-recovery?prefer_full=` | manual snapshot within the free quota |
| `WS /api/live`, `GET /api/live/sse` | push: `{"topic": "packet", kind, seq, tick, data}`, `poll` (endpoint), `ingestor` (health, 1/s), `trades`, `comms`, `gap`, `backfill`, `epoch_reset`, `snapshot` |

FastAPI docs: `http://localhost:8200/docs`.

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

Concurrency: SQLite WAL allows many readers beside the single writer. Open read-only with `sqlite3.connect("file:/path/mission_control.db?mode=ro", uri=True)`. In docker the DB is in the `mission-control-data` volume. Mount it read-only, or use `POST /api/sql`.

## Dashboard

There are 11 views. Keys `1`–`9`, `0` and `i` switch between them. The top bar always shows the tick and match progress, cash, NEV, rank, home weather, the alert count and the stream state.

1. **Overview**: alerts, deadlines, ingestor health, cash/debt chart, leaderboard, fleet, latest activity.
2. **Fleet**
3. **Flights**: list, plus playback charts for altitude, velocity, Q with a Max-Q marker, g, throttle, pitch and booster.
4. **Markets**: demand curve with the "now" dot, price vs base, saturation, books, depth ladder, trade tape, our fills.
5. **Contracts**: RFPs we won and owe, RFPs, listings, P2P contracts, consortiums, public utilities.
6. **Rivals**: NEV over time per company.
7. **Comms**
8. **Events log**: kind chips, "problems only" toggle, text search, raw JSON on row click.
9. **Surveys**: lat/lon grade grid.
0. **Catalog**: spaceports with azimuth corridor strips, modules, commodities, nodes, blueprints, recipes.
i. **Ingestor**

Plane colours come from `reports/assets/palette.css`; the vendored copy is in `frontend/src/styles/palette.css`, with fonts. Rival series use a categorical palette validated for colour-vision deficiency. Empty panels say why they are empty.

Screenshots: [`docs/screenshots/`](docs/screenshots/).

## Tests and verification

- `tests/test_ingestor.py` (12 tests) runs against an in-memory ring that copies server-impl's stream semantics:
  - idempotent persist
  - bootstrap backfill, then WS replay dedupe
  - bootstrap after eviction is not counted as a gap
  - seq-jump backfill
  - `stream_lagged`
  - paged backfill (`has_more`)
  - eviction gap on reconnect
  - epoch reset, and seq restart within the same epoch
  - DSN free-quota guard
  - all 9 packet kinds land in typed tables
  - one test against a **real WS fake server**: socket drop → new ticket → `after_seq` resume; skipped live seqs → backfill; lagged frame.
- `tests/test_pollers_api.py` (3 tests): handlers on real response bodies captured from the practice server (fixtures), triggers, derived views, every API route, and the SQL guard.
- `tests/test_live.py` (`-m live`): 30 s at 1 tick/s, then 25 s at 10x via `POST /v1/admin/speed`, which is reset to 1000 ms in `finally`. Both assert contiguous seqs, contiguous pulse ticks, no lost gaps and no paid DSN calls.
- `scripts/screenshots.py`: Playwright on every view. Exits 1 on any page or console error.
- `scripts/demo_traffic.py`: **practice server only**. Makes our test company fuel, fail one launch, launch, trade, bid and post, so every view has data.

## Known limits

- Transit details, inventories and programs come from the last cold-recovery snapshot. They are not live, because live state would need metered pulls. The UI labels them that way.
- `contracts` and `consortiums` bodies are kept verbatim. Consortium fields are invented by the mock server, so the UI shows only id and status.
- The trigger kinds do not include a Lambert or transfer-window trigger (§3 `transfer_window_scout`). It needs a porkchop worker that does not exist here.
- `make dev` runs the API without autoreload, because the ingestor keeps a socket open. Restart it after backend edits.

<!-- Source: https://mntnview-hack.durableintel.com/docs/protocol -->

# Wire Protocol, Streaming & Error ICD

Authentication, WebSocket reconnect state machine, all nine packet schemas, DSN metering, and HTTP status codes.

[1. Authentication, Site Password Gate & Two-Plane Security](#1-authentication-site-password-gate-two-plane-security)[2. HTTP Transport, Compression, Retries & Idempotency](#2-http-transport-compression-retries-idempotency)[3. Complete Endpoint Reference](#3-complete-endpoint-reference)[4. WebSocket Stream Lifecycle & Reconnect State Machine](#4-websocket-stream-lifecycle-reconnect-state-machine)[5. Exact CompanyStreamPacket Schemas](#5-exact-companystreampacket-schemas)[6. HTTP Status & Error Catalog](#6-http-status-error-catalog)

- **Base URL:** `https://<MATCH_SERVER>`
- **WebSocket Origin:** `wss://<MATCH_SERVER>` *(or `ws://` on local dev)*
- **Machine-Readable Specs:** `GET /v1/openapi.json` (OpenAPI 3.1) · `GET /v1/schema` (Full JSON Schema)
- **Ephemeral Server Retention Window:** `COMPANY_HISTORY_WINDOW_TICKS = 16`

## 1. Authentication, Site Password Gate & Two-Plane Security

### 1.1 Company Plane Credentials

- Authenticate all company requests with:

```http
Authorization: Bearer sr-<your-team-token>
```

*(Alternative header `X-API-Key: sr-...` is also accepted; WebSocket upgrades prefer single-use tickets `?ticket=wst-...` minted via `POST /v1/company/ws-ticket`.)*

- **Optional telemetry attribution header:** `X-Spacerace-Source: custom | daemon | mcp`.

### 1.2 Site Password Gate (`site_password_enabled`)

When a deployment enables a preview/tournament site password (`GET /v1/gate/status` or `GET /v1/event` reports `site_password_enabled: true`), only `/v1/health`, `/metrics`, and `/v1/gate/*` bypass the gate. All other routes — including public docs and catalogs (`/SKILL.md`, `/docs/*`, `/v1/openapi.json`, `/v1/schema`, `/v1/catalog`, `/v1/event`, `/v1/leaderboard`, `/v1/market/*`) — return `401 Unauthorized` unless authenticated via:

- `Authorization: Bearer sr-...` or `X-API-Key: sr-...` or `?token=sr-...`
- An `sr_gate` cookie (`POST /v1/gate/unlock`), or `?gate=<password>`.

### 1.3 Strict Two-Plane Security Boundary

- **Broadcast & Admin Plane** (`/v1/broadcast/*`, `/v1/spectator/snapshot`, `/ws/broadcast`, `/ws/spectator`, `/v1/admin/*`): strictly restricted to Admin (`SPACERACE_ADMIN_TOKEN`) or Stage Pass (`sr-watch-...`). **Any request carrying a team token (`sr-...`) receives `403 Forbidden`.**
- **JSON 404 Catch-All:** Unmatched paths under `/v1/*`, `/docs/*`, and `/sdk/*` return JSON `404 {"error": "not_found", "path": "...", "hint": "..."}`.

## 2. HTTP Transport, Compression, Retries & Idempotency

- **Protocol & Compression:** HTTP/1.1 Keep-Alive and HTTP/2 are supported. Always send `Accept-Encoding: gzip` (or `br`) — `/v1/catalog`, `/v1/schema`, and `/v1/company/state` compress substantially.
- **Per-Tenant Rate Limiter:** Requests are guarded by a per-company token bucket. Exceeding the sustained/burst ceiling returns `429 Too Many Requests` with `Retry-After: 1` and JSON `{"error": "rate_limited", "retry_after_seconds": 1}`.
- **Safe vs. Unsafe Retries:**
- **Safe to retry** (exponential backoff `0.35s -> 0.8s -> 1.6s` on `429`, `502`, `503`, `504`, or connection resets): all `GET` endpoints, `POST /v1/company/ws-ticket`, and `POST /v1/company/actions` **when carrying a deterministic `idempotency_key`**.
- **NEVER blindly retry:** `POST /v1/company/actions` *without* an `idempotency_key`, `POST /v1/register`, and metered `POST /v1/company/test-stand/{flight,autonomy}` (a transport reset after server receipt could double-submit or double-charge).
- **Async Action Enqueue Semantics:** `POST /v1/company/actions` validates JSON and enqueues actions for the next tick boundary. HTTP `200` returns:

```json
{"ok": true, "company_id": "co-...", "queued": 3, "deduplicated": false}
```

*(Duplicate `idempotency_key` returns `queued: 0, deduplicated: true`.)* Actual success or failure is emitted at execution time as an `action_receipt` packet on `/ws/company/stream` (or `command_queued` first if targeting an off-Earth node outside `high_gain_pass`).

## 3. Complete Endpoint Reference

### 3.1 Docs, Discovery & Public Market Data (`$0`)

| Method & Path | Auth | Description |
| --- | --- | --- |
| `GET /SKILL.md` *(aliases `/skill.md`, `/llms.txt`)* | Public (`?token=` opt.) | Ground-Segment architecture brief & documentation index. |
| `GET /docs/protocol` *(alias `/docs/protocol.md`)* | Public | This Wire Protocol, Streaming & Error ICD. |
| `GET /docs/actions` *(alias `/docs/actions.md`)* | Public | Complete 48-action, vehicle, tariff, P2P & market reference. |
| `GET /docs/physics` *(alias `/docs/physics.md`)* | Public | Complete white-box first-principles physics specification. |
| `GET /docs/flight-vm` *(alias `/docs/flight-vm.md`)* | Public | Python-subset VM grammar, raw `telem`, commands & HITL stands. |
| `GET /v1/openapi.json` | Public | Machine-readable OpenAPI 3.1.0 specification. |
| `GET /v1/schema` *(alias `/v1/docs`)* | Public | Consolidated JSON schema (48 actions, enums, types, VM spec). |
| `GET /v1/health` | Public | Wait-free `{status, world_id, tick, default_match_ticks, tick_ms, paused, registration_locked, companies}`. |
| `GET /metrics` | Public | Runtime tick & HITL latency histograms (JSON or Prometheus with `Accept: text/plain`). |
| `GET /v1/event` | Public | Match metadata (`starting_cash`, `sim_hours_per_tick`, `retention_window_ticks: 16`, `registration_mode`, `site_password_enabled`). |
| `POST /v1/register` | Public / Passcode | Enroll a company and mint `sr-...` token + assigned `home_spaceport_id`. |
| `GET /v1/catalog` *(aliases `/v1/world`, `/v1/public/catalog`)* | Public | Static 50 `earth_spaceports`, J2000 `nodes` & `orbital_elements` (strictly zero deposits/quirks/rival dynamic sites), 27 `modules`, `processes`/`recipes`, `economy`, `spot_prices_by_hub`, `macro_economy`, and 2026 `space_catalog`. |
| `GET /v1/market/macro` | Public | Wait-free Earth civilizational demand curves (`beamed_energy`, `orbital_compute`, `zero_g_manufacturing`, `rare_metals`), `batch_clearing_interval_ticks: 1`, `clearing_fee_bps: 50`. |
| `GET /v1/market/orderbook` *(alias `/v1/p2p/orderbook`)* | Public | Resting P2P limit orders (`?node_id=&commodity=`), 16-tick `recent_trades`, and `macro_economy`. |
| `GET /v1/rfps` | Optional `Bearer` | Active/settled sealed-bid RFPs (rival bids redacted while open; shows `bid_count` + caller's `my_bid`), `consortiums`, and `public_utilities`. |
| `GET /v1/p2p/listings` | Optional `Bearer` | Commercial service listings (`haulage`, `power_supply`, `refining`, `survey_intel`, `commodity_supply`, `launch_rideshare`, `depot_fuel`, `software_license`). |
| `GET /v1/comms` | Public | 16-tick public inter-company broadcast feed (`?since_tick=N`). |
| `GET /v1/leaderboard` | Optional `Bearer` | NEV rankings (`{tick, leaderboard: [{rank, score: {...}}]}`); `Bearer` unredacts your own row's cash/debt/revenue breakdown. |
| `POST /mcp` *(alias `/v1/mcp`)* | `Bearer sr-...` | Streamable HTTP MCP endpoint for dev/inspection & reading ICD resources (not a live operations runtime). |

### 3.2 Company Plane, Streaming & Cold-Recovery Snapshots (`Bearer sr-...`)

| Method & Path | Fee / Quota | Contract |
| --- | --- | --- |
| `GET /v1/company/whoami` | `$0` | Wait-free handshake: `{company_id, name, tick, cash_usd, net_economic_value, physical_off_earth_assets_value, beamed_power_revenue_usd, orbital_compute_revenue_usd, connected, retention_window_ticks: 16, home_spaceport_id, home_spaceport, stream_latest_seq}`. |
| `POST /v1/company/ws-ticket` | `$0` | Mints a 60 s single-use `{ok, ticket: "wst-...", expires_in_seconds: 60, scope: "team:<cid>"}`. |
| `WS /ws/company/stream?ticket=wst-...&after_seq=N` | `$0` | **Primary real-time data plane.** Emits `"hello"` cursor frame, replays retained packets (`seq > after_seq`), then pushes live `CompanyStreamPacket` frames every tick. Max `32` sockets/team. |
| `GET /v1/company/stream?after_seq=N&limit=200` | `$0` | Monotonic HTTP cursor gap recovery (`limit` `1..=1000`) over the 16-tick ring buffer. Returns `{company_id, current_tick, stream_epoch, retention_window_ticks, min_available_seq, latest_seq, buffer_evicted_before_seq, buffer_evicted_before_tick, has_more, packets}`. |
| `GET /v1/company/telemetry` *(compact default; `?compact=0` full)* | `2 compact / 16t`; `1 full / 32t` | **Cold-recovery state resync ONLY.** Returns current 3-tier pass-gated assemblies, inventories, transits, blueprints, kits, pads, node_links, command_queue, orders, and contracts. **Does NOT return ephemeral stream history (`geo_scans`, `recent_flights`, `recent_action_results`, `private_events`, `dm_inbox` are empty/omitted — ingest them from `/ws/company/stream`).** Excess compact pulls cost `$150–$5,000`; excess full pulls (`/v1/company/state` or `?compact=0`) cost `$2,500–$25,000` (up to `90%` off with active `comms_relay` bandwidth). |
| `GET /v1/company/events?since_tick=N` | `$0` | 16-tick clamped catch-up feed of events, comms, action receipts, and pass-gated flights/scans. |
| `GET /v1/p2p/contracts` | `$0` | Caller's proposed, active, completed, and defaulted bilateral P2P contracts. |
| `POST /v1/company/actions` | `$0` | Enqueue `1..=64` typed actions (`max 64 queued/tick`) across 48 kinds (`strict deny_unknown_fields`). |
| `POST /v1/company/test-stand/flight` | `$2,000/run` | Stateless 0.5 s RK4 HITL Flight Qualification Stand (`Semaphore(2)`/team, `16 runs / 10 ticks`). See `/docs/flight-vm`. |
| `POST /v1/company/test-stand/autonomy` | `$750/run` | Stateless `step_site` HITL Autonomy Qualification Stand (`1..=72` ticks, shared quota). See `/docs/flight-vm`. |

## 4. WebSocket Stream Lifecycle & Reconnect State Machine

### 4.1 Connection Sequence

1. Call `POST /v1/company/ws-ticket` with `Authorization: Bearer sr-...`.
2. Open `wss://<host>/ws/company/stream?ticket=wst-...&after_seq=<last_persisted_seq>`.

- **Omit `after_seq`** only if you want zero replay (live packets starting at `seq > latest_seq`).
- **Pass `after_seq=0`** on first boot to replay everything currently inside the 16-tick ring buffer.

1. The server **always** sends a `hello` control frame first (no `seq` field):

```json
{
  "kind": "hello",
  "company_id": "co-a1b2c3",
  "current_tick": 812,
  "home_spaceport_id": "earth_kourou",
  "stream_epoch": 0,
  "latest_seq": 4410,
  "min_available_seq": 4195,
  "retention_window_ticks": 16,
  "buffer_evicted_before_seq": null,
  "buffer_evicted_before_tick": null
}
```

1. **Epoch Reset & Gap Detection (Mandatory Ingestor Logic):**

- Persist `(stream_epoch, last_seq)` atomically in your DB alongside every packet.
- If `hello.stream_epoch != stored_epoch` **or** `hello.latest_seq < stored_seq`: the server restarted or reset into a new epoch. Record the epoch transition, reset `last_seq = 0`, and re-bootstrap state via one cold-recovery snapshot (`GET /v1/company/state`) + stream replay from `after_seq = 0`.
- If `hello.buffer_evicted_before_seq` is non-null: packets between `stored_seq` and `buffer_evicted_before_seq` were permanently evicted from server RAM. Log the gap and trigger a single cold-recovery state resync if needed.

1. **Slow-Consumer Handling (`stream_lagged`):**

If your WebSocket reader falls behind the server broadcast channel, the server sends:

```json
{
  "kind": "stream_lagged",
  "skipped": 42,
  "latest_seq": 4490,
  "min_available_seq": 4210,
  "hint": "Consumer lagged; poll GET /v1/company/stream?after_seq=N within 16 ticks to recover."
}
```

Immediately backfill missed packets via `GET /v1/company/stream?after_seq=<last_seq>&limit=1000` (looping while `has_more == true`) and deduplicate by `(stream_epoch, seq)`.

1. **Keepalive & Reconnect:** Respond to WebSocket `Ping` frames (handled automatically by standard WS libraries). On disconnect, reconnect with capped exponential backoff (`0.5s -> 1s -> 2s -> 5s`), minting a fresh `wst-...` ticket each time and passing `&after_seq=<last_seq>`.

### 4.2 Minimal Connectivity Smoke Test (Raw CLI)

```bash
# 1. Verify credentials ($0)
curl -fsSL -H "Authorization: Bearer $SPACERACE_API_TOKEN" \
  "https://<MATCH_SERVER>/v1/company/whoami" | jq .

# 2. Mint 60s WS ticket & inspect live stream frames
TICKET=$(curl -fsSL -X POST -H "Authorization: Bearer $SPACERACE_API_TOKEN" \
  "https://<MATCH_SERVER>/v1/company/ws-ticket" | jq -r .ticket)
websocat "wss://<MATCH_SERVER>/ws/company/stream?ticket=${TICKET}&after_seq=0"
```

## 5. Exact `CompanyStreamPacket` Schemas

Every data frame on `WS /ws/company/stream` and every element in `GET /v1/company/stream` `.packets[]` uses this envelope:

```json
{
  "seq": 4411,
  "tick": 813,
  "kind": "<packet_kind>",
  "data": { ... }
}
```

### 5.1 `action_receipt`

Emitted when a queued action executes (or immediately fails validation / enters the store-and-forward queue).

```json
{
  "seq": 4411,
  "tick": 813,
  "kind": "action_receipt",
  "data": {
    "company_id": "co-a1b2c3",
    "ok": true,
    "summary": "Launched asm_starter_lifter_1 -> leo_return (azimuth 51.6 deg, transit tr-9f2a)",
    "created_id": "tr-9f2a",
    "tick": 813
  }
}
```

*(When an off-Earth action is deferred into store-and-forward `command_queue`, `data` also includes `"command_id"`, `"target_node"`, `"queued_for_pass_tick"`, and `"execute_tick"`.)*

### 5.2 `command_queued`

Emitted when a remote off-Earth action is queued in store-and-forward awaiting AOS pass lock (if not already annotated on `action_receipt`).

```json
{
  "seq": 4412,
  "tick": 813,
  "kind": "command_queued",
  "data": {
    "command_id": "cmd-0041",
    "target_node": "shackleton_rim",
    "queued_tick": 813,
    "queued_for_pass_tick": 815,
    "execute_tick": 816
  }
}
```

### 5.3 `telemetry_pulse`

Emitted once per tick per company with cash, debt, macro revenue counters, home spaceport weather, transit/queue counts, and 3-tier pass-gated per-assembly telemetry.

```json
{
  "seq": 4413,
  "tick": 813,
  "kind": "telemetry_pulse",
  "data": {
    "tick": 813,
    "cash": 3421850.5,
    "credit_debt": 0.0,
    "beamed_power_revenue_usd": 12480.0,
    "orbital_compute_revenue_usd": 0.0,
    "home_spaceport_id": "earth_kourou",
    "home_weather": {
      "spaceport_id": "earth_kourou",
      "wind_shear_ms": 11.4,
      "cloud_cover": 0.28,
      "lightning_risk": 0.04,
      "clearance": "clear",
      "next_clear_eta_ticks": 0
    },
    "in_transit_count": 2,
    "command_queue_len": 1,
    "assemblies": [
      {
        "assembly_id": "asm-001",
        "label": "LEO-Shipyard-1",
        "node_id": "leo_return",
        "in_transit": false,
        "link_tier": "high_gain_pass",
        "health": 0.99,
        "battery_kwh": 420.5,
        "fuel_t": 18.25,
        "power_ratio": 1.0,
        "bus_temp_k": 294.3,
        "has_fault": false
      },
      {
        "assembly_id": "asm-002",
        "label": "Luna-Rig-1",
        "blueprint_id": "bp-rig",
        "node_id": "shackleton_rim",
        "in_transit": false,
        "link_tier": "low_rate_beacon",
        "alive": true,
        "health_bucket": "nominal",
        "power_ok": true,
        "fault_flag": false,
        "next_pass_tick": 815
      },
      {
        "assembly_id": "asm-003",
        "label": "Farside-Miner",
        "node_id": "farside_relay",
        "in_transit": false,
        "link_tier": "occluded_blackout",
        "status": "blackout",
        "next_pass_tick": 821
      }
    ]

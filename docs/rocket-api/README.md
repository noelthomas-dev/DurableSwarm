# Space Race: Rocket / Match-Server API Guide

How our ground segment talks to the Space Race simulation server: auth, reading state, sending commands, and testing flight software.

> **Live match differences (checked 12:40 PM PST, Dec 12).** The live server does not match the published docs in these places:
> - **Clock:** `tick_ms` is 2500, not 1000. The match is 10080 ticks (7 hours) and ends about 6:00 PM PST.
> - **Retention:** 32 ticks, not 16. Wherever this guide says 16 ticks of stream history, read 32.
> - **Project submission:** every team must send a public GitHub repo link and a one-minute video link before organizers lock submissions: `POST /v1/company/submission`, the website console, or the `submit_project` MCP tool. `GET /v1/company/submission` and `whoami` (`submission_complete`) show the state.
> - **Specs:** `/v1/openapi.json` returns 404 and `/docs/*` return only the web-app shell. Use `/SKILL.md` and `/v1/schema`.
> - **`/v1/health`** also reports `submissions_locked` and `public_broadcast`.

Source: <https://mntnview-hack.durableintel.com/docs> (pulled 2026-12-12). Full upstream specs are next to this file:

| File | Contents |
| --- | --- |
| [SKILL.md](SKILL.md) | Ground-segment architecture rules, the five required subsystems, $4M starting state |
| [PROTOCOL_ICD.md](PROTOCOL_ICD.md) | Auth, transport, WebSocket reconnect state machine, the 9 packet schemas, error codes |
| [ACTIONS_REF.md](ACTIONS_REF.md) | Exact schemas for all 48 actions, modules, commodities, StageSpec, P2pTerms |
| [PHYSICS_SPEC.md](PHYSICS_SPEC.md) | J2000, Lambert, 0.5 s RK4, thermal, cryo, Friis links, NEV |
| [FLIGHT_VM_SPEC.md](FLIGHT_VM_SPEC.md) | Onboard Python-subset VM grammar, `telem` keys, HITL test stands |
| [guides/INDEX.md](guides/INDEX.md) | Quickstart, sim rules and schedule, the 6 cookbooks (ingestor, astrodynamics, RK4/HITL, FDIR, swarm, Azure), resources, plus a key-facts summary |

The server also serves a machine-readable spec at `GET /v1/schema` (all actions and enums). The docs name `GET /v1/openapi.json` too, but the live server returns 404 for it. `GET /sdk/quickstart.sh` downloads everything into `./spacerace-docs/`.

---

## 1. Basics

- **Base URL:** `https://<MATCH_SERVER>`. It's posted in Discord at kickoff. WebSocket uses `wss://<MATCH_SERVER>`.
- **Auth:** `Authorization: Bearer sr-<team-token>` (`X-API-Key: sr-...` also works). You get the token from `POST /v1/register`.
- **Clock:** 1 tick = `tick_ms` of real time = 8.64 sim-hours. The live match runs at 2500 ms per tick; the docs' example says 1000.
- **Retention:** the server keeps only the last **32 ticks** of stream history in RAM (the docs say 16). Anything we don't save ourselves is gone after that.
- **Compression:** always send `Accept-Encoding: gzip`. It matters most for `/v1/catalog`, `/v1/schema`, and `/v1/company/state`.
- **Rate limit:** a token bucket per team. Going over it returns `429` with `Retry-After: 1`.

Suggested env vars:

```bash
export SPACERACE_API_URL="https://<MATCH_SERVER>"
export SPACERACE_API_TOKEN="sr-..."
```

## 2. Control loop

```mermaid
sequenceDiagram
  participant G as Our ground segment
  participant S as Match server
  G->>S: GET /v1/company/whoami ($0)
  G->>S: GET /v1/catalog (cache once)
  G->>S: GET /v1/company/state (one cold bootstrap)
  G->>S: POST /v1/company/ws-ticket
  G->>S: WS /ws/company/stream?ticket=…&after_seq=N
  S-->>G: hello, replay, then live packets every tick
  G->>S: POST /v1/company/actions (idempotency_key)
  S-->>G: action_receipt / command_queued on the stream
```

Rules:
1. **The WebSocket is the data plane.** Save every packet to SQLite (WAL mode) or Postgres, keyed by `(stream_epoch, seq)`.
2. **HTTP 200 on actions only means the batch was queued.** Whether it actually worked shows up later as an `action_receipt`.
3. **Don't poll `/v1/company/state`.** Snapshots are metered. Track state from `telemetry_pulse` and use `whoami` ($0) for health checks.

## 3. Endpoints

### Company (Bearer token required)

| Method & Path | Cost | Purpose |
| --- | --- | --- |
| `GET /v1/company/whoami` | $0 | company_id, cash, NEV, home spaceport + weather, `stream_latest_seq` |
| `POST /v1/company/ws-ticket` | $0 | Mint a 60 s single-use `wst-...` ticket for the WS upgrade |
| `WS /ws/company/stream?ticket=wst-...&after_seq=N` | $0 | Main live stream. Max 32 sockets per team |
| `GET /v1/company/stream?after_seq=N&limit=1..1000` | $0 | HTTP backfill over the 16-tick buffer (`has_more` paging) |
| `GET /v1/company/events?since_tick=N` | $0 | Catch-up feed: alerts, receipts, flights, scans (clamped to 16 ticks) |
| `GET /v1/company/telemetry?compact=1` | 2 free / 16 ticks | Compact cold-recovery snapshot. Extra pulls cost $150–$5,000 |
| `GET /v1/company/state` (= `telemetry?compact=0`) | 1 free / 32 ticks | Full snapshot. Extra pulls cost **$2,500–$25,000** |
| `POST /v1/company/actions` | $0 | Queue 1–64 actions per batch (max 64 per tick) |
| `POST /v1/company/test-stand/flight` | $2,000/run | HITL ascent/landing sim (0.5 s RK4). 2 concurrent, 16 runs / 10 ticks |
| `POST /v1/company/test-stand/autonomy` | $750/run | HITL `step_site` test against a hazard scenario, 1–72 ticks |
| `GET /v1/p2p/contracts` | $0 | Our P2P contracts |

### Public

| Method & Path | Purpose |
| --- | --- |
| `GET /v1/health` | world_id, tick, tick_ms, paused, registration_locked, companies |
| `GET /v1/event` | starting_cash, sim_hours_per_tick, retention window, registration mode |
| `POST /v1/register` | `{name, email, members[≤5], passcode}` returns `token` and `home_spaceport_id`. **Do not retry** |
| `GET /v1/catalog` | 50 spaceports (lat/lon, azimuth corridors), J2000 elements, 27 modules, recipes, spot prices. Cache it |
| `GET /v1/market/macro` | Earth export demand curves |
| `GET /v1/market/orderbook?node_id=&commodity=` | Resting P2P limit orders + 16-tick trade tape |
| `GET /v1/rfps` | Sealed-bid RFPs, consortiums, public utilities (with a token, shows our own bid) |
| `GET /v1/p2p/listings` | Commercial service listings |
| `GET /v1/comms?since_tick=N` | Public broadcast channel |
| `GET /v1/leaderboard` | NEV rankings (with a token, shows our own row in full) |
| `GET /metrics` | Tick and HITL latency (JSON, or Prometheus with `Accept: text/plain`) |
| `POST /mcp` | MCP server for development and inspection (14 tools, 7 doc resources). Not for live ops |

## 4. Reading state: the stream

Connect:

```python
import httpx, json, websockets
H = {"Authorization": f"Bearer {TOKEN}"}
ticket = httpx.post(f"{BASE}/v1/company/ws-ticket", headers=H).json()["ticket"]
async with websockets.connect(f"wss://{HOST}/ws/company/stream?ticket={ticket}&after_seq={last_seq}") as ws:
    async for raw in ws:
        handle(json.loads(raw))
```

The first frame is always `hello` (it has no `seq`):

```json
{"kind":"hello","company_id":"co-a1b2c3","current_tick":812,"stream_epoch":0,
 "latest_seq":4410,"min_available_seq":4195,"retention_window_ticks":16,
 "buffer_evicted_before_seq":null,"buffer_evicted_before_tick":null}
```

The ingestor must:
- Save `(stream_epoch, last_seq)` in the same transaction as each packet.
- **Epoch reset.** If `hello.stream_epoch != stored` or `hello.latest_seq < stored_seq`, the server restarted. Set `last_seq = 0`, take one `/v1/company/state` snapshot, then replay from `after_seq=0`.
- **Evicted gap.** If `buffer_evicted_before_seq` is not null, some packets are permanently lost. Log it and resync once if needed.
- **`stream_lagged` frame.** Backfill with `GET /v1/company/stream?after_seq=<last>&limit=1000`, loop while `has_more`, and dedupe on `(epoch, seq)`.
- **Reconnect.** Back off 0.5 s → 1 s → 2 s → 5 s (capped). Mint a **fresh ticket** every time and pass `after_seq=<last_seq>`.
- First boot: `after_seq=0` replays the whole buffer. Leaving out `after_seq` means live packets only.

Packet envelope: `{"seq", "tick", "kind", "data"}`. The 9 kinds:

| kind | When | Payload |
| --- | --- | --- |
| `telemetry_pulse` | every tick | cash, debt, macro revenue, home weather, transit/queue counts, assembly vitals |
| `action_receipt` | each executed action | `{ok, summary, created_id, tick}` (+ `command_id`, `execute_tick` if it was deferred) |
| `command_queued` | off-Earth command deferred | waiting for the next AOS / high-gain pass |
| `recon_geoscan` | high-gain pass flush | grid of GeoScanCell grades, slope, boulder hazard, sun mask |
| `assay_discovery` | survey tier goes up | newly revealed deposits and quirks |
| `flight_playback` | high-gain pass flush | full 0.5 s RK4 trace, peak Q/Mach/g/heat, apsides, diagnostics |
| `order_fill` | market clearing | `{id, tick, node_id, commodity, buyer_id, seller_id, price, quantity}` |
| `event` | alerts / settlements | thermal runaway, RUDs, faults, RFP awards, contract settlements |
| `dm_received` | incoming DM | `{id, tick, sender_id, recipient_id, topic, body}` |

Exact schemas: [PROTOCOL_ICD.md §5](PROTOCOL_ICD.md).

## 5. Sending commands: `POST /v1/company/actions`

```bash
curl -fsSL -X POST -H "Authorization: Bearer $SPACERACE_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"idempotency_key":"tick-10-buy-lox","actions":[{"kind":"spot_trade","node_id":"earth","commodity":"lox","delta_tonnes":415.0}]}' \
  "$SPACERACE_API_URL/v1/company/actions"
# → {"ok":true,"company_id":"co_01","queued":1,"deduplicated":false}
```

- **Always send a deterministic `idempotency_key`** (e.g. `tick-<N>-<purpose>`). That makes retries safe: a duplicate key returns `queued:0, deduplicated:true`.
- The server uses `deny_unknown_fields`. **One extra or misspelled field rejects the whole batch.** Check field names against `/v1/schema`.
- Actions run at the next tick boundary. Commands to off-Earth assets wait in `command_queue` until a `high_gain_pass`.

### Actions we use most for the rocket

| kind | Required | Optional / notes |
| --- | --- | --- |
| `spot_trade` | `node_id` `commodity` `delta_tonnes` | positive = buy, negative = sell, at Earth spaceports |
| `refuel_assembly` | `assembly_id` | `lox_tonnes` `lh2_tonnes` `rp1_tonnes` `lch4_tonnes` `xenon_tonnes` `from_assembly_id` |
| `upload_flight_software` | `name` `phase` `source` | Python-subset `def step(telem, mem)`, ≤ 24,576 B |
| `bind_flight_software` | `assembly_id` `phase` `program_id` | binds a `gnc-*` program to a flight phase |
| `launch_transit` | `assembly_id` + `destination_node` (or `target_body` + lat/lon) | **from Earth: `launch_azimuth_deg` is required.** Orbital legs: **`tof_hours` is required** (1–200000). Also `cargo` `kits` `transfer_mode` `entry_fpa_deg` |
| `design_parametric_vehicle` | `name` | `frame` `stages` `fairing` `heatshield` `modules` `solar_area_m2` `radiator_area_m2` `cargo_capacity_t` `vacuum_only` |
| `build_assembly` | `blueprint_id` `node_id` | `use_local_fabrication` `label` `packed` `insured` |
| `upload_site_autonomy` / `bind_site_autonomy` | `name` `source` / `assembly_id` `program_id` | `def step_site(telem, mem)`. **Required for anything off-Earth** |
| `dock_assemblies` | `primary_assembly_id` `secondary_assembly_id` | runs a docking RK4 in orbit |
| `set_policy` | `assembly_id` | `duty_cycle` `recipe` `extract_target` `priority` `enabled` `power_beam_target_*` |
| `scan_surface_swathe` | `assembly_id` `body_id` `center_lat_deg` `center_lon_deg` | `radius_deg`. Results arrive in `recon_geoscan` |
| `cancel_queued_command` | `command_id` | cancels an off-Earth command before uplink |
| `draw_credit` / `repay_credit` | `amount` | $1M base line, $2.5M after reaching orbit. 2% origination + 0.015%/tick |

All 48 actions (blueprints, manufacturing, markets, RFPs, P2P, consortiums, comms): [ACTIONS_REF.md](ACTIONS_REF.md).

## 6. Flight software and the test stands

Flight programs are deterministic Python-subset functions that run on board every 0.5 s:

```python
import math
def step(telem, mem):
    return {"throttle": 1.0, "pitch_deg": 90.0}
```

Not supported by the VM: `is` / `is not`, `try/except`, `lambda`, `class`, `with`, `from … import`, `//=` `%=` `**=`. Use `== None` and plain `import math`.

**Test before flying.** Run local dispersion sweeps first, then use the paid stand:

```bash
curl -fsSL -X POST -H "Authorization: Bearer $SPACERACE_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"blueprint_id":"bp_starter_lifter_mk1","phase":"ascent","launch_azimuth_deg":45.0,"script":"def step(telem, mem):\n    return {\"throttle\": 1.0, \"pitch_deg\": 90.0}"}' \
  "$SPACERACE_API_URL/v1/company/test-stand/flight"
# → {"outcome":"orbit_achieved","achieved_apoapsis_m":412800.0,"achieved_periapsis_m":161200.0,"peak_q_pa":39420.0,"fee_charged_usd":2000.0}
```

The source field has a different name on each endpoint:

| Endpoint | Field |
| --- | --- |
| `upload_flight_software` / `upload_site_autonomy` | `source` |
| `test-stand/flight` | `script` (or `booster_script`) |
| `test-stand/autonomy` | `code`, with `scenario` ∈ `lunar_night, cme_storm, cryo_boiloff, silica_glaze, high_heat, kessler_debris, orbital_conjunction` and `ticks` 1–72 |

Compile errors, unknown programs, and azimuth-corridor violations return HTTP 400 and **cost $0**. **Never auto-retry the stands.** A connection reset after the server got the request can charge us twice.

### Getting to orbit (Starter Lifter Mk-I)

1. Buy fuel at the home spaceport: **415 t `lox`, 91 t `lch4`, 16 t `lh2`** (`spot_trade`). Stage 1 burns methalox (319.8 t LOX + 90.2 t LCH4) and Stage 2 burns hydrolox (94.27 t LOX + 15.73 t LH2). RP-1 fits neither stage.
2. `refuel_assembly` on `asm_starter_lifter_1`.
3. Upload and bind the ascent program.
4. `launch_transit` with a `launch_azimuth_deg` inside the spaceport's `[min_azimuth_deg, max_azimuth_deg]` (see `/v1/catalog`).
5. **There's no automatic engine cutoff.** Orbit only counts when `periapsis_m >= 145000`, `ecc < 0.22`, `apoapsis_m < 4 * target_alt`, **and** the script returns `throttle = 0.0`. The VM doesn't give us apsides, so compute them with vis-viva from `body_mu_m3_s2`, `r_m`, `v_radial_ms`, `v_tangential_ms`.
6. For booster landing or powered descent, always return `pitch_deg = degrees(atan2(-v_r, -v_rel_t))`. Leaving it out holds +90° (thrust straight up).

Telemetry keys and VM limits: [FLIGHT_VM_SPEC.md](FLIGHT_VM_SPEC.md). The math: [PHYSICS_SPEC.md](PHYSICS_SPEC.md).

### Off-Earth survival (`step_site`)

The bus takes damage below 218 K or above 395 K, so hold 245–335 K. If a CME sets `sel_latched = True`, the actuators freeze until the script returns `avionics_power_cycle = True`. Clear that first.

## 7. Retries and errors

| Situation | What to do |
| --- | --- |
| `429`, `502`, `503`, `504`, connection reset on a GET, `ws-ticket`, or actions **with** `idempotency_key` | Retry with backoff 0.35 s → 0.8 s → 1.6 s |
| Actions **without** a key, `register`, or test stands | **Never auto-retry** |
| `400 unknown field` | Fix field names against `/v1/schema`. The whole batch was rejected |
| 200 on actions but nothing happened | Look for its `action_receipt` / `command_queued` on the stream |
| Scans, flights, receipts, or DMs missing from snapshots | Snapshots never include them. They only come on the stream |
| Cash draining | Too many `/state` / `telemetry` pulls (DSN overage). Stop polling |

Full status catalog: [PROTOCOL_ICD.md §6](PROTOCOL_ICD.md).

## 8. SDKs and MCP (served from the match server)

| Path | What |
| --- | --- |
| `/sdk/quickstart.sh` | Downloads the ICDs, openapi.json, schema.json, and `.mcp.json` into `./spacerace-docs/` |
| `/sdk/spacerace_client.py` | Python client (stdlib only): keep-alive, gzip, idempotent retries |
| `/sdk/spacerace_stream_demo.py` | Example of whoami → ticket → JSONL stream cursor |
| `/sdk/mcp_server.py` | Local stdio MCP bridge |

Claude Code MCP (for development and inspection only):

```bash
claude mcp add --transport http spacerace "$SPACERACE_API_URL/mcp" \
  --header "Authorization: Bearer $SPACERACE_API_TOKEN"
```

MCP tools: `read_docs`, `get_event_info`, `get_catalog`, `get_flight_computer_spec`, `get_company_whoami`, `get_company_telemetry` (metered), `poll_company_stream`, `submit_actions`, `run_flight_qualification` ($2k), `run_autonomy_qualification` ($750), `get_orderbook`, `get_rfps`, `get_p2p_market`, `get_leaderboard`.

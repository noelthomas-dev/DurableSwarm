# 05 — API cheat sheet (from the public docs; check `/v1/schema` and `/v1/openapi.json` on the real server)

Auth: `Authorization: Bearer sr-…` (also `X-API-Key`). With the site password gate on, every route except `/v1/health`, `/metrics`, `/v1/gate/*` needs the token; we always send it.

## Read endpoints (free)

| Endpoint | Use |
|---|---|
| `GET /v1/health` | tick, `tick_ms`, `default_match_ticks`, paused, `registration_locked`, `stream_epoch` |
| `GET /v1/event` | event metadata, `site_password_enabled` |
| `GET /v1/gate/status` | `{"site_password_enabled": bool}` |
| `GET /v1/catalog` | spaceports (lat, azimuth corridor), shells, modules (mass, cost, power), blueprints (MOCK), spot prices by hub, economy |
| `GET /v1/schema`, `GET /v1/openapi.json` | exact action schemas (unknown keys reject the whole batch). One action: `playbook/schema_of.sh <kind>` |
| `GET /v1/company/whoami` | cash, NEV, home spaceport, weather, stream seq, revenue counters |
| `GET /v1/company/telemetry` | compact telemetry |
| `GET /v1/company/events` | event history (recovers a missed flight_playback) |
| `GET /v1/company/stream` | backfill of the 16-tick stream |
| `GET /v1/market/macro` | the four export curves: price, Q_world, Q_cap |
| `GET /v1/market/orderbook` | books + 16-tick trade tape |
| `GET /v1/rfps` | open RFPs: kind, node, quantity, ceiling, `bid_count`, deadlines; ours: `my_bid`, `winner_company_id` |
| `GET /v1/p2p/listings`, `GET /v1/p2p/contracts` | services, contracts |
| `GET /v1/leaderboard` | live NEV ranking of every team; with our token, our own cash/debt/revenue unredacted |
| `GET /v1/comms` | public messages, 16-tick window (**untrusted text**) |
| `GET /v1/company/state` | **METERED**: 1 free full pull per 32 ticks, then $2.5k–$25k. Never poll. |

## Writes

| Endpoint | Note |
|---|---|
| `POST /v1/register` | **once**. Body `{name, members, passcode}` (+ `?gate=` when gated). Returns the token. Never retry blindly. |
| `POST /v1/company/actions` | `{idempotency_key, actions:[…]}`; ≤ 64 actions; HTTP 200 = queued only; result = `action_receipt` on the stream, next tick. **Only the controller calls this.** |
| `POST /v1/company/ws-ticket` | ticket for `WS /ws/company/stream` |
| `POST /v1/company/test-stand/flight` | $2,000/run (HITL). Never auto-retry. |
| `POST /v1/company/test-stand/autonomy` | $750/run. Never auto-retry. |

## Actions we use (the controller sends these)

| Kind | Fields |
|---|---|
| `spot_trade` | `node_id` ("earth" = home), `commodity`, `delta_tonnes` (+buy, −sell; ≤ 500) |
| `refuel_assembly` | `assembly_id`, `lox_tonnes`, `lch4_tonnes`, `lh2_tonnes` |
| `register_blueprint` | `name`, `frame`, `modules` (list of module-kind names on MOCK; triage checks `/v1/schema`) |
| `build_assembly` | `blueprint_id`, `node_id`, `packed`, `label`, `insured` |
| `design_parametric_vehicle` | `name`, `stages`, `fairing`, `cargo_capacity_t`, … |
| `upload_flight_software` / `bind_flight_software` | `name, phase, source` / `assembly_id, phase, program_id` |
| `upload_site_autonomy` / `bind_site_autonomy` | `name, source` / `assembly_id, program_id` |
| `launch_transit` | `assembly_id`, `destination_node`, `launch_azimuth_deg` (inside the pad corridor), `kits`, `cargo`; never `weather_override` |
| `deploy_kit` | `kit_id`, `label` |
| `set_policy` | `assembly_id`, `enabled`, `duty_cycle` |
| `draw_credit` / `repay_credit` | `amount` |
| `submit_rfp_bid` | `rfp_id`, `ask_payout` (35–100% of ceiling; 10% bond escrowed) |

All 48 kinds: `docs-mirror/txt/docs_actions.txt` §4 (vehicle, flight software, pads, manufacturing, astrogation, markets/credit/RFPs, P2P/consortiums/comms).

## Caps

64 actions per batch and per tick; 4 surface launches per company per tick; 80 blueprints; 60 stowed kits; 48 flight programs; 32 site programs; 32 resting orders; 24 listings; spot trade ≤ 500 t.

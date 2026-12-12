# trigger relay

Forwards mission-control `triggers` rows as signed JSON webhooks, so durable workflows can sleep and wake on events instead of polling.

Source: `POST $MC_URL/api/sql` with `SELECT ... FROM triggers WHERE id > ? ORDER BY id LIMIT 200` (`/api/triggers` returns newest first, which makes a gap-free cursor awkward). Cursor = `triggers.id`, saved after every event in `RELAY_STATE`. First start begins at the current max id (no history replay) unless `RELAY_REPLAY=1`.

## Env
| var | default | |
|---|---|---|
| MC_URL | http://mission-control:8200 | |
| RELAY_WEBHOOK_URLS | empty | comma list; empty = log-only dry mode |
| RELAY_SECRET | empty | if set, header `X-Relay-Signature: sha256=<hmac of body>` |
| RELAY_POLL_S | 2 | |
| RELAY_STATE | /data/relay_state.json | cursor + counters + last 100 failures |
| RELAY_KINDS | empty | raw-kind allow list; empty = all |
| RELAY_PORT | 8430 | `GET /healthz`, `GET /stats` |
| RELAY_REPLAY | 0 | `1` = start from id 0 on first start |

## Delivery
POST JSON, 5 s timeout, to every URL (in parallel); 5 attempts per URL with waits 1/2/4/8 s between them. After that the failure goes to state and `/stats`, and the cursor moves on. Events go out in id order, one at a time. Header `Idempotency-Key = sha256(kind|ref|tick|cursor)`. Delivery is at-least-once: a crash between delivery and the state write re-sends that one event with the same key.

Body: `{event, kind, tick, ref, summary, severity, payload, source:"mission-control", id, created_at}`.

## Kind -> event
Table is `EVENT_MAP` at the top of `relay.py`.
- pad_weather_changed: weather_change
- action_resolved: failed_receipt, rfp_status_change, contract_state_change, event_rfp_award, event_contract_settled
- flight_completed: flight_playback, event_first_orbit, event_booster_recovered, event_arrived
- market_event: price_move, new_rfp, rfp_bid_count_change, new_listing, new_consortium, new_public_utility, tariff_change, event_warning
- rank_change: rank_change, rival_nev_drop
- other: everything else (dm_received, comms_mention, assembly_fault, assay_discovery, geoscan_flush, server_paused/resumed, stream_gap, epoch_reset/archived, ingestor_bootstrap, ingest_parse_error, dsn_skipped)

## Run
`docker build -t trigger-relay . && docker run -v relay-data:/data -e MC_URL=... -e RELAY_WEBHOOK_URLS=... trigger-relay`

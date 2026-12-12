# weather-watch

Read-only launch-weather monitor for our home spaceport (currently `earth_tanegashima`). It watches the
telemetry pulses that mission-control already ingests and answers one question: **is launching now low-risk?**

Verdicts (each with human-readable reasons):

| verdict | meaning |
|---|---|
| `GO` | clear, shear calm/stable, no rise projected within `WX_GO_HORIZON` ticks (8), data fresh |
| `HOLD` | clear but a front is BUILDING (shear rising off baseline, scrub usually ~5-7 ticks away), still CLEARING after a storm / settling (3 calm ticks), or clearance `caution` |
| `NO_GO` | clearance `scrub` (launch held on pad); includes `est_go_tick` = tick + next_clear_eta + learned caution tail + settle |
| `UNKNOWN` | stale data: ingestor not streaming, last packet > 20 s old, or pulses lag the server tick |

Thresholds (baseline, caution, scrub shear) are learned from the DB history (max clear / min caution / min scrub),
falling back to 22 / 35 m/s. Clearance appears shear-driven on the real server.

## Read-only guarantee
- Only talks to `127.0.0.1`: mission-control `POST /api/sql` (single SELECT/WITH, enforced in code; the DB is
  opened `mode=ro` server-side) and `GET /api/health`; optional `GET 127.0.0.1:8410/v1/status`; `docker ps -a`.
- Never contacts the match server, never POSTs actions/plans/agent-ops. Non-local URLs are refused in code.
- Load: 2 tiny indexed queries every 2 s; pulse history is fetched incrementally only when the tick advances
  (full 1500-tick refetch every 100 ticks); health/docker/controller every 15 s.
- Writes only to its own SQLite: `data/weather_watch.db` (`assessments` per tick, `alerts` on transitions).

## Endpoints (127.0.0.1:8420 only)
- `/` dark auto-refreshing (3 s) dashboard: verdict badge, shear sparkline with thresholds, climatology, storms, infra, alerts
- `GET /api/status` full current assessment JSON
- `GET /api/alerts?after_id=N` alerts newer than N (verdict change, front building, scrub start/end, data stale/recovered, container down/up, mission waiting while GO)
- `GET /api/history?ticks=N` per-tick weather + verdicts
- `GET /healthz`

Tunnel from your laptop: `ssh -L 8420:localhost:8420 azvm` then open http://localhost:8420

## Operate
```
systemctl status weather-watch          # state
journalctl -u weather-watch -f          # alerts are logged here too
systemctl stop weather-watch            # stop (disable: systemctl disable --now weather-watch)
python3 weather_watch.py --selftest     # synthetic storm ramp assertions
python3 weather_watch.py --once         # one live analysis, prints status JSON
```
Config via env (see `weather-watch.env.example`): MC_URL, CONTROLLER_URL, WX_PORT, WX_INTERVAL_S,
WX_GO_HORIZON, WX_STALE_S, WX_DB, WX_SETTLE_TICKS.

## Optional Claude brief (off by default)
On a verdict change (at most every 20 ticks) a background thread asks Claude for a 2-3 sentence narration of the
computed digest. It never changes the verdict; failures are logged and ignored. The `anthropic` SDK is installed
in `./.venv` (the service itself runs on stdlib `/usr/bin/python3` and loads the venv only when enabled).
```
cp weather-watch.env.example weather-watch.env && chmod 600 weather-watch.env
# edit: WX_LLM=1 and ANTHROPIC_API_KEY=sk-ant-...   (optional WX_LLM_MODEL, default claude-opus-5-5)
systemctl restart weather-watch
```
Uses `claude-opus-5-5`, effort `low`, max_tokens 1024, with server-side refusal fallbacks (`fallbacks: "default"`).

#!/usr/bin/env bash
# Practice only: run the mock server at N x speed for S seconds and watch whether mission-control, agent-ops and
# the team-controller keep up; then restore 1.0 and confirm /v1/health tick_ms 1000.
#   scripts/speed_check.sh [speed=10] [seconds=45]
set -euo pipefail
SPEED="${1:-10}"; SECS="${2:-45}"
API="${SPACERACE_ADMIN_URL:-http://localhost:8100}"; ADMIN="${ADMIN_TOKEN:-admin-dev-token}"
j() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }
admin_speed() { curl -fsS -X POST -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d "{\"sim_speed\": $1}" "$API/v1/admin/speed" >/dev/null; }
snap() {
  local srv mc ao ct
  srv="$(curl -fsS "$API/v1/health" | j 'd["tick"], d["tick_ms"]')"
  mc="$(curl -fsS localhost:8200/api/health | j 'd["ingestor"]["last_tick"], d["ingestor"]["seq_lag"], d["ingestor"]["gap_seqs_unrecoverable"], d["ingestor"]["state"]')"
  ao="$(curl -fsS localhost:8300/api/status | j 'd["tick"], d["queue"]["depth"], d["queue"]["max_in_flight_observed"], d["queue"]["overlaps_recent"]')"
  ct="$(curl -fsS localhost:8410/v1/status 2>/dev/null | j 'd["tick"], d["stream_connected"]' || echo 'n/a')"
  printf '%s  server(tick,ms)=%s  mc(tick,lag,lost,state)=%s  agent-ops(tick,queue,max_inflight,overlaps)=%s  controller(tick,ws)=%s\n' \
    "$(date +%T)" "$srv" "$mc" "$ao" "$ct"
}
trap 'admin_speed 1.0 || true' EXIT
snap
start_tick="$(curl -fsS "$API/v1/health" | j 'd["tick"]')"
admin_speed "$SPEED"; echo "speed -> ${SPEED}x"
for _ in $(seq 1 $((SECS / 5))); do sleep 5; snap; done
admin_speed 1.0; echo "speed -> 1.0"
sleep 4; snap
end_tick="$(curl -fsS "$API/v1/health" | j 'd["tick"]')"
echo "ticks covered: $start_tick..$end_tick"
curl -fsS "$API/v1/health" | j '"health tick_ms=%s sim_speed=%s" % (d["tick_ms"], d.get("sim_speed"))'
SQL="SELECT COUNT(DISTINCT tick) AS pulses, MIN(tick) AS lo, MAX(tick) AS hi FROM telemetry_pulses WHERE tick BETWEEN $start_tick AND $end_tick"
curl -fsS -X POST localhost:8200/api/sql -H 'content-type: application/json' -d "{\"sql\": \"$SQL\"}" \
  | j '"mission-control telemetry_pulses: %s distinct ticks in %s..%s (expected %s)" % (d["rows"][0][0], d["rows"][0][1], d["rows"][0][2], d["rows"][0][2]-d["rows"][0][1]+1)'

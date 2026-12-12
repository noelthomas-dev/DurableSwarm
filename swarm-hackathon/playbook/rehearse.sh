#!/usr/bin/env bash
# Dress rehearsal of the T+0 opening against a FRESH practice server (never the real match).
#   playbook/rehearse.sh http://127.0.0.1:18931 /tmp/rehearsal-dir [controller-http-port] [extra triage args...]
# Registers a company, runs catalog_triage, writes a controller config with the triage payload, starts the
# controller (first-orbit mission with the revenue kit), and logs wall-clock time of every mission transition,
# then watches orbital_compute revenue for 90 ticks. Output: <dir>/timeline.txt
set -euo pipefail
URL=${1:?server url}; DIR=${2:?work dir}; PORT=${3:-18932}; shift 3 || true
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$DIR"
T0=$(date +%s.%N)
el() { python3 -c "import time;print(f'{time.time()-$T0:7.1f}s')"; }
log() { echo "$(el) $*" | tee -a "$DIR/timeline.txt"; }
: > "$DIR/timeline.txt"
log "T+0 register"
REG=$(curl -fsS -X POST -H 'Content-Type: application/json' \
  -d "{\"name\":\"Rehearsal $(date +%H%M%S)\",\"email\":\"r@example.invalid\",\"members\":[\"a\"],\"passcode\":\"spacerace\"}" "$URL/v1/register")
TOKEN=$(echo "$REG" | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
SP=$(echo "$REG" | python3 -c 'import sys,json;print(json.load(sys.stdin)["home_spaceport_id"])')
echo "{\"token\":\"$TOKEN\"}" > "$DIR/company.json"; chmod 600 "$DIR/company.json"
log "registered home=$SP"
python3 "$ROOT/playbook/catalog_triage.py" --url "$URL" --token "$TOKEN" --out "$DIR/triage" "$@" > "$DIR/triage.txt"
log "triage done: $(grep -A1 '6. VERDICT' "$DIR/triage.txt" | tail -1 | cut -c1-150)"
python3 - "$ROOT/team-sample/config/controller.toml" "$DIR/triage/payload.toml" "$DIR/controller.toml" <<'EOF'
import sys, tomllib
base = tomllib.loads(open(sys.argv[1]).read())
try:
    pl = tomllib.loads(open(sys.argv[2]).read())
except FileNotFoundError:
    pl = {}
import os
if os.environ.get("EXTRA_TOML"):
    for sec, vals in tomllib.loads(open(os.environ["EXTRA_TOML"]).read()).items():
        pl.setdefault(sec, {}).update(vals)
for sec, vals in pl.items():
    if sec != "payload":
        base.setdefault(sec, {}).update(vals)
base["qualify"]["sweep_seeds"] = 20          # rehearsal: shorter local sweep
out = []
def emit(d, prefix=None):
    scal = {k: v for k, v in d.items() if not isinstance(v, dict)}
    if prefix: out.append(f"[{prefix}]")
    for k, v in scal.items():
        if isinstance(v, bool): s = "true" if v else "false"
        elif isinstance(v, str): s = '"' + v + '"'
        elif isinstance(v, list):
            items = []
            for x in v:
                if isinstance(x, dict): items.append("{" + ", ".join(f'{a} = "{b}"' if isinstance(b, str) else f"{a} = {b}" for a, b in x.items()) + "}")
                elif isinstance(x, str): items.append('"' + x + '"')
                else: items.append(str(x))
            s = "[" + ", ".join(items) + "]"
        else: s = str(v)
        out.append(f"{k} = {s}")
    out.append("")
    for k, v in d.items():
        if isinstance(v, dict): emit(v, k)
emit(base)
if "payload" in pl:
    emit({"payload": pl["payload"]})
open(sys.argv[3], "w").write("\n".join(out))
EOF
log "controller config written; starting controller"
cd "$ROOT/team-sample"
SPACERACE_API_URL="$URL" SPACERACE_API_TOKEN="$TOKEN" CONTROLLER_DB="$DIR/controller.db" CONTROLLER_HTTP_PORT=$PORT \
  CONTROLLER_PLANS_INBOX="$DIR/inbox" nohup uv run python -m controller run --config "$DIR/controller.toml" > "$DIR/controller.log" 2>&1 &
echo $! > "$DIR/controller.pid"
last=""
for i in $(seq 1 600); do
  sleep 1
  st=$(curl -fsS "http://127.0.0.1:$PORT/v1/status" 2>/dev/null | python3 -c '
import sys,json
d=json.load(sys.stdin); ms=d.get("missions") or []
m=ms[0] if isinstance(ms,list) and ms else (list(ms.values())[0] if isinstance(ms,dict) and ms else {})
print(m.get("state","?"), d.get("tick", (d.get("view") or {}).get("tick","?")))' 2>/dev/null || echo "? ?")
  state=${st% *}
  if [ "$state" != "$last" ]; then log "mission -> $st"; last=$state; fi
  case "$state" in DONE|FAILED) break;; esac
done
W=$(curl -fsS -H "Authorization: Bearer $TOKEN" "$URL/v1/company/whoami")
log "whoami: $(echo "$W" | python3 -c 'import sys,json;d=json.load(sys.stdin);print({k:d.get(k) for k in ("tick","cash_usd","net_economic_value","physical_off_earth_assets_value","orbital_compute_revenue_usd","credit_limit_usd","reached_orbit")})')"
WATCH=${WATCH:-90}
for j in $(seq 1 $((WATCH/30))); do
  sleep 30
  curl -fsS "http://127.0.0.1:$PORT/v1/status" 2>/dev/null | python3 -c '
import sys,json
d=json.load(sys.stdin); ms=d.get("missions") or []
ms = ms if isinstance(ms,list) else list(ms.values())
print("missions:", " ".join(f"{m.get(\"id\",m.get(\"mission_id\",\"?\"))}={m.get(\"state\")}" for m in ms))' >> "$DIR/timeline.txt" 2>/dev/null || true
  W=$(curl -fsS -H "Authorization: Bearer $TOKEN" "$URL/v1/company/whoami")
  log "+$((j*30))s whoami: $(echo "$W" | python3 -c 'import sys,json;d=json.load(sys.stdin);print({k:d.get(k) for k in ("tick","cash_usd","net_economic_value","orbital_compute_revenue_usd")})')"
done
kill "$(cat "$DIR/controller.pid")" 2>/dev/null || true
log "rehearsal end"

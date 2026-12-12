#!/usr/bin/env bash
# Register the team ONCE (or adopt an existing token) and write it to .env, so mission-control, the
# team-controller and agent-ops all act for the same company.
#
#   scripts/bootstrap_team.sh                          # register "Our Team" on the practice server (localhost:8100)
#   scripts/bootstrap_team.sh --name "Rocket Lab B"    # pick the company name
#   scripts/bootstrap_team.sh --token sr-xxxx          # match day: a teammate already registered; verify + save
#   scripts/bootstrap_team.sh --adopt-mission-control  # practice: reuse the token in the running mission-control
#   scripts/bootstrap_team.sh --url https://<match> --passcode <code> --name "Our Team"   # match day register
#
# Options:
#   --force                  replace a token already in .env (otherwise the script only verifies it)
#   --reset-team-volumes     practice only: delete the mission-control, team-controller and agent-ops volumes when
#                            they hold data for a DIFFERENT company (never touches server-impl-data)
#
# POST /v1/register is never retried (docs_protocol s2): a second call creates a second company.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT/.env"
NAME="Our Team"
TOKEN=""
ADOPT=0
FORCE=0
RESET=0
URL="${BOOTSTRAP_API_URL:-}"
PASSCODE="${SPACERACE_PASSCODE:-}"

die() { echo "bootstrap: $*" >&2; exit 1; }
env_get() { [ -f "$ENV_FILE" ] && grep -E "^$1=" "$ENV_FILE" | tail -n1 | cut -d= -f2- | sed -e 's/[[:space:]]*#.*$//' -e 's/^"//' -e 's/"$//' || true; }

while [ $# -gt 0 ]; do
  case "$1" in
    --name) NAME="$2"; shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    --url) URL="$2"; shift 2 ;;
    --passcode) PASSCODE="$2"; shift 2 ;;
    --adopt-mission-control) ADOPT=1; shift ;;
    --force) FORCE=1; shift ;;
    --reset-team-volumes) RESET=1; shift ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) die "unknown option $1 (see --help)" ;;
  esac
done

command -v curl >/dev/null || die "curl is required"
command -v python3 >/dev/null || die "python3 is required (JSON parsing)"

# Host-side URL. Containers reach the mock as server-impl:8100; this script runs on the host.
if [ -z "$URL" ]; then
  URL="$(env_get SPACERACE_API_URL)"
  case "$URL" in ""|*server-impl*) URL="http://localhost:8100" ;; esac
fi
URL="${URL%/}"
[ -n "$PASSCODE" ] || PASSCODE="$(env_get SPACERACE_PASSCODE)"

json() { python3 -c "import json,sys; d=json.load(sys.stdin); print(d$1)"; }

whoami() {  # $1 token -> prints "company_id<TAB>name<TAB>home" or fails
  local body
  body="$(curl -fsS -m 10 -H "Authorization: Bearer $1" "$URL/v1/company/whoami")" || return 1
  printf '%s' "$body" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['company_id'], d.get('name',''), d.get('home_spaceport_id',''), sep='\t')"
}

curl -fsS -m 10 "$URL/v1/health" >/dev/null || die "match server not reachable at $URL/v1/health"

existing="$(env_get SPACERACE_API_TOKEN)"
if [ -n "$existing" ] && [ "$FORCE" = 0 ] && [ -z "$TOKEN" ] && [ "$ADOPT" = 0 ]; then
  if who="$(whoami "$existing")"; then
    echo "bootstrap: .env already has a valid token -> $(echo "$who" | cut -f1) \"$(echo "$who" | cut -f2)\" home=$(echo "$who" | cut -f3)"
    TOKEN="$existing"
  else
    die ".env token is rejected by $URL (whoami failed). Re-run with --force to replace it."
  fi
fi

if [ -z "$TOKEN" ] && [ "$ADOPT" = 1 ]; then
  TOKEN="$(docker exec mission-control sh -c 'cat "${MC_TOKEN_FILE:-/data/token}"' 2>/dev/null | tr -d '[:space:]')" \
    || die "could not read the token from the mission-control container (is it running?)"
  [ -n "$TOKEN" ] || die "mission-control has no token file"
fi

if [ -z "$TOKEN" ]; then
  case "$URL" in
    http://localhost*|http://127.0.0.1*) [ -n "$PASSCODE" ] || PASSCODE="spacerace" ;;
    *) [ -n "$PASSCODE" ] || die "match server: pass --passcode <event passcode> (or SPACERACE_PASSCODE)" ;;
  esac
  echo "bootstrap: registering \"$NAME\" on $URL (one call, never retried)"
  body="$(python3 -c 'import json,sys; print(json.dumps({"name": sys.argv[1], "members": ["team"], "passcode": sys.argv[2]}))' "$NAME" "$PASSCODE")"
  # site password gate (docs_protocol 1.2): only /v1/health and /v1/gate/* bypass it, so register needs ?gate=<password>
  REG_URL="$URL/v1/register"
  if curl -fsS -m 8 "$URL/v1/gate/status" 2>/dev/null | grep -q '"site_password_enabled": *true'; then
    GATE="${SPACERACE_GATE_PASSWORD:-$PASSCODE}"
    REG_URL="$URL/v1/register?gate=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1]))' "$GATE")"
    echo "bootstrap: site password gate is ON: registering with ?gate=<SPACERACE_GATE_PASSWORD or passcode>"
  fi
  res="$(curl -sS -m 20 -X POST -H 'Content-Type: application/json' --data-binary "$body" "$REG_URL")" \
    || die "register request failed (do NOT retry blindly: check the server's company list first)"
  TOKEN="$(printf '%s' "$res" | python3 -c "import json,sys; print(json.load(sys.stdin).get('token',''))" 2>/dev/null || true)"
  [ -n "$TOKEN" ] || die "register did not return a token: $res"
  mkdir -p "$ROOT/.local"
  printf '%s\n' "$res" > "$ROOT/.local/register-response.json"
  chmod 600 "$ROOT/.local/register-response.json"
fi

who="$(whoami "$TOKEN")" || die "token rejected by $URL/v1/company/whoami"
CID="$(echo "$who" | cut -f1)"
echo "bootstrap: team company = $CID \"$(echo "$who" | cut -f2)\" home=$(echo "$who" | cut -f3)"

# Write .env: keep every other line, set the token, switch off per-service auto-registration.
[ -f "$ENV_FILE" ] || cp "$ROOT/.env.example" "$ENV_FILE"
python3 - "$ENV_FILE" "$TOKEN" "$URL" <<'PY'
import sys, re
path, token, url = sys.argv[1], sys.argv[2], sys.argv[3]
want = {"SPACERACE_API_TOKEN": token, "MC_AUTO_REGISTER_NAME": "", "CONTROLLER_AUTO_REGISTER_NAME": ""}
if not re.match(r"https?://(localhost|127\.0\.0\.1)(:|/|$)", url):
    want["SPACERACE_API_URL"] = url   # a real server: containers must use it too (practice keeps the compose default)
lines = open(path).read().splitlines()
seen = set()
for i, line in enumerate(lines):
    m = re.match(r"^([A-Z0-9_]+)=", line)
    if m and m.group(1) in want:
        lines[i] = f"{m.group(1)}={want[m.group(1)]}"
        seen.add(m.group(1))
lines += [f"{k}={v}" for k, v in want.items() if k not in seen]
open(path, "w").write("\n".join(lines) + "\n")
PY
chmod 600 "$ENV_FILE"
echo "bootstrap: wrote SPACERACE_API_TOKEN to $ENV_FILE$(grep -q "^SPACERACE_API_URL=" "$ENV_FILE" && echo " (and SPACERACE_API_URL)")"

# Volumes from an earlier practice company would mix two companies' packets in one DB.
PROJ="${COMPOSE_PROJECT_NAME:-$(env_get COMPOSE_PROJECT_NAME)}"; PROJ="${PROJ:-swarm-hackathon}"
vol_token() {  # $1 volume, $2 file inside -> token or empty
  docker volume inspect "$1" >/dev/null 2>&1 || return 0
  docker run --rm -v "$1:/v:ro" alpine sh -c "cat /v/$2 2>/dev/null" 2>/dev/null | python3 -c '
import json,sys
s=sys.stdin.read().strip()
try: print(json.loads(s).get("token",""))
except Exception: print(s)' || true
}
stale=()
if command -v docker >/dev/null; then
  t="$(vol_token ${PROJ}_mission-control-data token)"
  [ -n "$t" ] && [ "$t" != "$TOKEN" ] && stale+=(mission-control)
  t="$(vol_token ${PROJ}_team-controller-data company.json)"
  [ -n "$t" ] && [ "$t" != "$TOKEN" ] && stale+=(team-controller)
  if [ "${#stale[@]}" -gt 0 ] && [[ " ${stale[*]} " == *" mission-control "* ]]; then
    stale+=(agent-ops)   # its cards/plans were built from mission-control's old company
  fi
fi
if [ "${#stale[@]}" -gt 0 ]; then
  if [ "$RESET" = 1 ]; then
    for s in "${stale[@]}"; do
      docker compose -f "$ROOT/docker-compose.yml" --profile team rm -sf "$s" >/dev/null 2>&1 || true
      docker volume rm "${PROJ}_${s}-data" >/dev/null && echo "bootstrap: removed volume ${PROJ}_${s}-data (old company)"
    done
  else
    echo "bootstrap: WARNING volumes hold data for a different company: ${stale[*]}"
    echo "           practice fix: scripts/bootstrap_team.sh --reset-team-volumes   (server-impl-data is never touched)"
  fi
fi

case "$URL" in
  *localhost*|*127.0.0.1*|*server-impl*)
cat <<EOF

Next (practice, local mock):
  docker compose up -d --build                                   # server-impl, mission-control, agent-ops
  docker compose --profile team up -d --build team-controller    # the 1 s control loop (same token)
  mission-control  http://localhost:8201     agent-ops  http://localhost:8301     controller  http://localhost:8410/v1/status
EOF
  ;;
  *)
cat <<EOF

Next (MATCH: playbook/PLAYBOOK.md section 5; never start the mock):
  set -a; . ./.env; set +a
  docker compose up -d --no-deps --no-build mission-control
  python3 playbook/catalog_triage.py --url "\$SPACERACE_API_URL" --token "\$SPACERACE_API_TOKEN" --out .local/triage
EOF
  ;;
esac

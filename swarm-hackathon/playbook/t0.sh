#!/usr/bin/env bash
# The whole deterministic T+0 opening in one command. Runs ON THE DROPLET from ~/swarm-hackathon
# (from a laptop: matchkit/bin/t0 ... which ssh-es here). Every step is logged with elapsed seconds.
#
#   playbook/t0.sh --url URL --passcode PASS --name "Team"           # register (ONCE) + open
#   playbook/t0.sh --url URL --token sr-...                          # a teammate already registered: adopt
#   playbook/t0.sh --resume                                          # registration done; redo triage→controller
#
# Options:
#   --accept-check   triage verdict "CAPTAIN CHECK" counts as GO (default: NO-GO = flight 1 flies empty, branch B)
#   --no-controller  stop after writing team-sample/config/match.toml (inspect, then start by hand)
#   --wipe           with --resume: wipe the team volumes first (controller said STALE STATE)
#
# Order: register → clock → ingestor → triage → (go/no-go rule) → merge config → controller → first check.
# Never re-registers: if .env already holds a token that whoami accepts for this URL, the register step is skipped.
set -uo pipefail
cd "$(dirname "$0")/.."
URL="" PASS="" NAME="" TOKEN="" ACCEPT=0 RESUME=0 NOCTL=0 WIPE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --url) URL="$2"; shift 2;; --passcode) PASS="$2"; shift 2;; --name) NAME="$2"; shift 2;;
    --token) TOKEN="$2"; shift 2;; --accept-check) ACCEPT=1; shift;; --resume) RESUME=1; shift;;
    --no-controller) NOCTL=1; shift;; --wipe) WIPE=1; shift;; *) echo "t0: unknown arg $1" >&2; exit 2;;
  esac
done
T0=$(date +%s.%N); mkdir -p .local/triage
LOG=.local/t0-$(date +%H%M%S).log
log() { printf '%6.1fs  %s\n' "$(echo "$(date +%s.%N) - $T0" | bc)" "$*" | tee -a "$LOG"; }
die() { log "STOP: $*"; exit 1; }
envload() { set -a; . ./.env; set +a; }

# new company => the team services must start from EMPTY state (practice DBs would replay old missions/streams)
wipe_team_state() {
  local proj="${COMPOSE_PROJECT_NAME:-$(basename "$PWD")}" v
  docker compose rm -sf mission-control team-controller agent-ops >/dev/null 2>&1 || true
  for v in mission-control team-controller agent-ops; do
    docker volume rm "${proj}_${v}-data" >/dev/null 2>&1 && log "wiped volume ${proj}_${v}-data (old company state)"
  done
  rm -f .local/triage/branch.toml
  return 0
}

# 1. register (once) -------------------------------------------------------------------------------------
envload
if [ "$RESUME" = 1 ]; then
  log "resume: using .env token for ${SPACERACE_API_URL:-?}"
  [ "$WIPE" = 1 ] && wipe_team_state
elif [ -n "$TOKEN" ]; then
  log "adopt token"; scripts/bootstrap_team.sh --force --reset-team-volumes --url "$URL" --token "$TOKEN" 2>&1 | grep '^bootstrap:' | grep -v -i 'token=' | tail -3 | tee -a "$LOG"
  [ "${PIPESTATUS[0]}" = 0 ] || die "bootstrap --token failed (token rejected by whoami?)"
  wipe_team_state
else
  [ -n "$URL" ] && [ -n "$PASS" ] || die "need --url and --passcode (or --token, or --resume)"
  if [ "${SPACERACE_API_URL:-}" = "$URL" ] && [ -n "${SPACERACE_API_TOKEN:-}" ] && \
     curl -fsS -m 8 -H "Authorization: Bearer $SPACERACE_API_TOKEN" "$URL/v1/company/whoami" >/dev/null 2>&1; then
    log "already registered on $URL (whoami ok): NOT registering again"
  else
    log "register \"$NAME\" on $URL"
    scripts/bootstrap_team.sh --force --reset-team-volumes --url "$URL" --passcode "$PASS" --name "${NAME:-Our Team}" 2>&1 \
      | grep '^bootstrap:' | grep -v -i 'token=' | tail -4 | tee -a "$LOG"
    [ "${PIPESTATUS[0]}" = 0 ] || die "registration failed: do NOT retry blindly (a 2nd register = a 2nd company). Read the bootstrap error above; a 401/gate error created nothing."
    wipe_team_state
  fi
fi
envload
[ -n "${SPACERACE_API_TOKEN:-}" ] || die ".env has no SPACERACE_API_TOKEN"
U=$SPACERACE_API_URL; AUTH="Authorization: Bearer $SPACERACE_API_TOKEN"

# 2. clock ---------------------------------------------------------------------------------------------
H=$(curl -fsS -m 8 "$U/v1/health" 2>/dev/null)
log "health: $(echo "$H" | jq -c '{tick, tick_ms: (.tick_ms // .tick_interval_ms), match_ticks: (.default_match_ticks // .match_ticks // .match_end_tick), status: (.status // .ok)}' 2>/dev/null)"
W=$(curl -fsS -m 8 -H "$AUTH" "$U/v1/company/whoami")
log "whoami: $(echo "$W" | jq -c '{company: (.company_id // .id), home: .home_spaceport_id, tick, cash_usd, credit_limit_usd}')"

# 3. ingestor ------------------------------------------------------------------------------------------
docker compose up -d --no-deps --no-build mission-control >/dev/null 2>&1 || die "mission-control did not start"
log "mission-control up"

# 4. triage --------------------------------------------------------------------------------------------
python3 playbook/catalog_triage.py --url "$U" --token "$SPACERACE_API_TOKEN" --out .local/triage > .local/triage.txt 2>&1 \
  || { tail -20 .local/triage.txt; die "triage crashed (see .local/triage.txt): fix with Claude Code, or start with --no-controller"; }
grep -E 'MISMATCH|WARN' .local/triage.txt | head -8 | sed 's/^/          /' | tee -a "$LOG"
VERDICT=$(grep '>>>' .local/triage.txt | head -1 | sed 's/^ *>>> //')
log "VERDICT: $VERDICT"
grep -q MISMATCH .local/triage.txt && die "schema MISMATCH: a field the controller sends is not in /v1/schema. Fix before flying."

# 5. go/no-go rule -------------------------------------------------------------------------------------
EXTRA=()
printf '# branch decision written by t0 (merged last by playbook/remerge.sh)\n' > .local/triage/branch.toml
case "$VERDICT" in
  GO*) log "branch A: bus on flight 1";;
  "CAPTAIN CHECK"*)
    if [ "$ACCEPT" = 1 ]; then log "CAPTAIN CHECK accepted (--accept-check): branch A"
    else printf '[payload]\nfirst_flight = false   # t0: CAPTAIN CHECK defaulted to NO-GO\n' >> .local/triage/branch.toml
         log "CAPTAIN CHECK defaulted to NO-GO: branch B (flight 1 empty, bus on the next lifter)"; fi;;
  NO-GO*) log "triage NO-GO: payload.toml already encodes the branch";;
  *) die "no verdict line in triage output";;
esac

# 6. merge + validate -----------------------------------------------------------------------------------
python3 playbook/merge_config.py team-sample/config/controller.toml .local/triage/payload.toml playbook/match_overrides.toml \
  .local/triage/branch.toml -o team-sample/config/match.toml > .local/merge.txt 2>&1 || { cat .local/merge.txt; die "config rejected"; }
grep -E '^\[(payload|relaunch|rfp)\]' .local/merge.txt >> "$LOG"
log "match.toml written and validated (full [payload]/[relaunch]/[rfp] in $LOG and .local/merge.txt)"
[ "$NOCTL" = 1 ] && { log "stopping before the controller (--no-controller)"; exit 0; }

# 7. controller ----------------------------------------------------------------------------------------
CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build --force-recreate team-controller >/dev/null 2>&1 \
  || die "team-controller did not start"
log "team-controller up on config/match.toml"
S=""
for i in $(seq 1 30); do
  S=$(curl -fsS -m 3 localhost:8410/v1/status 2>/dev/null | jq -r '[.missions[]? | "\(.id // .mission_id)=\(.state)"] | join(" ")' 2>/dev/null)
  [ -n "$S" ] && { log "controller: $S"; break; }
  docker compose logs --tail 20 team-controller 2>/dev/null | grep -q 'STALE STATE' && \
    die "controller refused a DB from another company (STALE STATE). Fix: playbook/t0.sh --resume --wipe"
  sleep 1
done
[ -n "$S" ] || die "controller not answering on :8410 after 30 s: docker compose logs --tail 40 team-controller"
# flight 1 must pass the local sweep + stand (QUALIFIED) before the opening counts as done
for i in $(seq 1 90); do
  ST=$(curl -fsS -m 3 localhost:8410/v1/status 2>/dev/null | jq -r '[.missions[]? | select((.id // .mission_id) | startswith("first-orbit")) | .state] | last // ""')
  case "$ST" in
    PLANNED|"") sleep 1;;
    FAILED) WHY=$(curl -fsS -m 3 localhost:8410/v1/missions/first-orbit 2>/dev/null | jq -c '.history[-1] | {reason: (.evidence.reason // .reason), pass_rate: .evidence.pass_rate, failures: [(.evidence.failures // [])[:3][] | {payload_t, shear_ms, diag, peri_km: (.peri_km|floor?)}], stand: (.evidence.outcome // null)}' 2>/dev/null)
            die "flight 1 FAILED before launch: $WHY -> skill crash-diagnosis (pre-flight sweep), fix, then: bin/dr 'curl -s -X POST -H \"Authorization: Bearer \$CONTROLLER_HTTP_TOKEN\" localhost:8410/v1/clear/first-orbit' (the controller retries as first-orbit-r1)";;
    *) log "flight 1 passed qualification: $ST"; break;;
  esac
done
case "$ST" in PLANNED|"") die "flight 1 not qualified after 90 s (state=${ST:-none}): opening NOT done. curl localhost:8410/v1/timeline; docker compose logs --tail 40 team-controller";; esac
log "T+0 opening done. Next: playbook/check.sh at T+4, T+7; agent-ops at T+8; RFP check at T+10. Log: $LOG"

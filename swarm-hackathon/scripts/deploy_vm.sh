#!/usr/bin/env bash
# Optional: deploy the team stack to a fresh Ubuntu VM over SSH.
#   scripts/deploy_vm.sh user@host [--with-server] [--with-controller] [--dry-run] [--ssh-opts "-i key -p 22"]
#
# What it does, in order:
#   1. installs Docker Engine + compose plugin on the VM if missing (get.docker.com), adds the user to the docker group
#   2. rsyncs this repo to ~/swarm-hackathon on the VM, minus .git, node_modules, .venv, .local, runtime data dirs, dist/, caches
#   3. copies .env if it exists here (team token, provider, URLs); without it the stack starts tokenless
#   4. docker compose up -d --build: mission-control + agent-ops (and server-impl only with --with-server,
#      the team-controller only with --with-controller)
#   5. prints the URLs
#
# Match day: point .env at the real server first (SPACERACE_API_URL=https://..., SPACERACE_API_TOKEN=sr-...),
# AGENT_OPS_PROVIDER=anthropic + ANTHROPIC_API_KEY. The local qwen provider needs a model server reachable from the VM.
# Ports opened on the VM: 8200/8201 (mission-control), 8300/8301 (agent-ops), 8410 (controller), 8100 (mock server).
# They bind 0.0.0.0: firewall the VM (or use its tailnet address only) if it has a public IP.
set -euo pipefail

usage() { sed -n '2,17p' "$0"; exit "${1:-0}"; }
[ $# -ge 1 ] || usage 1
TARGET=""; WITH_SERVER=0; WITH_CTRL=0; DRY=0; SSH_OPTS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --with-server) WITH_SERVER=1; shift ;;
    --with-controller) WITH_CTRL=1; shift ;;
    --dry-run) DRY=1; shift ;;
    --ssh-opts) SSH_OPTS="$2"; shift 2 ;;
    -h|--help) usage 0 ;;
    -*) echo "unknown option $1" >&2; usage 1 ;;
    *) TARGET="$1"; shift ;;
  esac
done
[ -n "$TARGET" ] || usage 1

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE_DIR="swarm-hackathon"
HOST="${TARGET#*@}"
# shellcheck disable=SC2206   # intentional word splitting of user-supplied ssh options
SSH=(ssh $SSH_OPTS "$TARGET")
run() { if [ "$DRY" = 1 ]; then printf '[dry-run]'; printf ' %q' "$@"; echo; else "$@"; fi; }

echo "== 1/5 docker on $TARGET"
# shellcheck disable=SC2016   # $USER must expand on the VM, not here
run "${SSH[@]}" 'set -e
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
  sudo sh /tmp/get-docker.sh
fi
sudo docker compose version >/dev/null
sudo usermod -aG docker "$USER" || true
command -v rsync >/dev/null 2>&1 || (sudo apt-get update -qq && sudo apt-get install -y -qq rsync)'

echo "== 2/5 rsync repo -> $TARGET:~/$REMOTE_DIR"
run rsync -az --delete -e "ssh $SSH_OPTS" \
  --exclude '.git/' --exclude 'node_modules/' --exclude '.venv/' --exclude '.local/' \
  --exclude '/agent-ops/data/' --exclude '/mission-control/data/' --exclude '/team-sample/plans/inbox/' \
  --exclude 'dist/' --exclude '__pycache__/' --exclude '.pytest_cache/' --exclude '*.db' --exclude '*.db-wal' \
  --exclude '*.db-shm' --exclude '.env' \
  "$ROOT/" "$TARGET:$REMOTE_DIR/"

echo "== 3/5 .env"
if [ -f "$ROOT/.env" ]; then
  run rsync -az -e "ssh $SSH_OPTS" --chmod=F600 "$ROOT/.env" "$TARGET:$REMOTE_DIR/.env"
else
  echo "no .env here: run scripts/bootstrap_team.sh first (the stack would start without a team token)"
fi

echo "== 4/5 docker compose up"
SERVICES="mission-control agent-ops"
PROFILE=""
[ "$WITH_SERVER" = 1 ] && SERVICES="server-impl $SERVICES"
if [ "$WITH_CTRL" = 1 ]; then SERVICES="$SERVICES team-controller"; PROFILE="--profile team"; fi
NODEPS="--no-deps"; [ "$WITH_SERVER" = 1 ] && NODEPS=""
run "${SSH[@]}" "cd $REMOTE_DIR && sudo docker compose $PROFILE up -d --build $NODEPS $SERVICES && sudo docker compose $PROFILE ps"

echo "== 5/5 URLs"
cat <<EOF
mission-control  http://$HOST:8201   (API http://$HOST:8200)
agent-ops        http://$HOST:8301   (API http://$HOST:8300)
$( [ "$WITH_CTRL" = 1 ] && echo "controller       http://$HOST:8410/v1/status" )
$( [ "$WITH_SERVER" = 1 ] && echo "mock server      http://$HOST:8100/swagger" )
Without --with-server, set SPACERACE_API_URL in .env to a server the VM can reach (the real match server on the day).
EOF

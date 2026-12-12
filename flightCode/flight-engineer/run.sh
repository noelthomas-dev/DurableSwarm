#!/usr/bin/env bash
# flight-engineer in a throwaway container. Sources are mounted read-only; only this directory is writable;
# only ANTHROPIC_API_KEY is passed in (and only for `improve`), so the game token is never inside the container.
#   ./run.sh test site_fdir_v4
#   ./run.sh compare site_fdir_v1 site_fdir_v4
#   ./run.sh improve --target lifter_safe_v1 --goal "..." --max-usd 4.0
#   ./run.sh preflight [--seeds N] [--post]     # simulate the live config before launch (no model call)
#   ./run.sh launch-check [--max-usd 3]         # preflight, one improve run on a failing program, preflight again
#   ./run.sh selftest            # pytest for the tool itself
set -euo pipefail
FE="$(cd "$(dirname "$0")" && pwd)"
SRC="${FE_SRC:-/root/swarm-hackathon}"
IMAGE="${FE_IMAGE:-swarm-hackathon/agent-ops:sdk}"
NET="${FE_NET:-swarm-hackathon_default}"

mounts=()
for d in flight_sw site_sw sim tools config; do
  mounts+=(-v "$SRC/team-sample/$d:/src/team-sample/$d:ro")
done
for f in "$SRC"/.local/site_*_v5.py; do
  [ -f "$f" ] && mounts+=(-v "$f:/src/local/$(basename "$f"):ro")
done

envs=(-e FE_ROOT=/fe -e FE_SRC_TEAM=/src/team-sample -e FE_SRC_LOCAL=/src/local
      -e FE_MC_URL=http://mission-control:8200 -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/fe/.deps
      -e HOME=/tmp -e FE_SDK_HOME=/tmp/fe-sdk-home)
for a in "$@"; do
  if [ "$a" = "improve" ] || [ "$a" = "launch-check" ]; then
    ANTHROPIC_API_KEY="$(grep -m1 '^ANTHROPIC_API_KEY=' "$SRC/.env" | cut -d= -f2- | tr -d '"'"'"'\r')"
    export ANTHROPIC_API_KEY
    envs+=(-e ANTHROPIC_API_KEY)   # by name: the value never appears on a command line
    break
  fi
done

name="flight-engineer-$(date +%s)-$$"
rm_flag=(--rm)
[ -n "${FE_KEEP:-}" ] && rm_flag=() && echo "container kept as $name (docker diff $name; docker rm $name)" >&2

if [ "${1:-}" = "selftest" ]; then
  shift
  cmd=(python -m pytest -q -p no:cacheprovider /fe/tests "$@")
else
  cmd=(python /fe/flight_engineer.py "$@")
fi
exec docker run "${rm_flag[@]}" --name "$name" --memory 2g --cpus 1 --pids-limit 256 \
  --read-only --tmpfs /tmp:rw,exec,size=512m --cap-drop ALL --security-opt no-new-privileges \
  --network "$NET" --entrypoint "" -w /fe "${mounts[@]}" -v "$FE:/fe" "${envs[@]}" "$IMAGE" "${cmd[@]}"

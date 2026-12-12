#!/usr/bin/env bash
# ./director.sh status | once | arm <order-id> "<name>" | disarm <order-id> | test | stop | resume
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
case "${1:-status}" in
  test) cd "$D" && exec python3 -m unittest -q test_director ;;
  stop) touch "$D/STOP"; echo "kill switch set: report only" ;;
  resume) rm -f "$D/STOP"; echo "kill switch cleared" ;;
  status) systemctl is-active launch-director.service 2>/dev/null || true; exec python3 "$D/director.py" status ;;
  *) exec python3 "$D/director.py" "$@" ;;
esac

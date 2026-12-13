#!/usr/bin/env bash
# ./watch.sh start | stop | status | run [--dry-run] | uninstall
# Docs watcher: every 5 minutes compare the public Space Race manual and schema with the saved baseline.
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)"
TIMER=docs-scout-watch.timer
SERVICE=docs-scout-watch.service
case "${1:-status}" in
  start)
    systemctl link "$D/$SERVICE" "$D/$TIMER" >/dev/null 2>&1 || true
    systemctl daemon-reload
    systemctl start "$TIMER"
    systemctl is-active "$TIMER" ;;
  stop)
    systemctl stop "$TIMER" "$SERVICE" 2>/dev/null || true
    echo "docs watcher stopped (baseline and log kept; './watch.sh start' resumes)" ;;
  uninstall)
    systemctl disable --now "$TIMER" "$SERVICE" 2>/dev/null || true
    systemctl daemon-reload
    echo "docs watcher units unlinked" ;;
  status)
    systemctl is-active "$TIMER" 2>/dev/null || true
    systemctl list-timers "$TIMER" --no-pager 2>/dev/null | sed -n '1,3p' || true
    exec python3 "$D/docs_watch.py" --status ;;
  run)
    shift
    exec python3 "$D/docs_watch.py" "$@" ;;
  *)
    echo "usage: $0 start | stop | status | run [--dry-run] | uninstall" >&2
    exit 2 ;;
esac

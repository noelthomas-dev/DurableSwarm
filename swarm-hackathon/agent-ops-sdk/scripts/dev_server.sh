#!/bin/bash
# Start/stop a local agent-ops server (no docker). Usage: scripts/dev_server.sh start|stop|restart [provider]
cd "$(dirname "$0")/.."
PIDF=data/server.pid
stop() { if [ -f $PIDF ]; then kill "$(cat $PIDF)" 2>/dev/null; rm -f $PIDF; sleep 1; fi; }
start() {
  mkdir -p data
  AGENT_OPS_PROVIDER="${1:-${AGENT_OPS_PROVIDER:-local}}" PYTHONPATH=backend nohup .venv/bin/python -m agent_ops serve \
    --port "${AGENT_OPS_PORT:-8300}" --ui-port "${AGENT_OPS_UI_PORT:-8301}" > data/server.log 2>&1 &
  echo $! > $PIDF; echo "agent-ops pid $(cat $PIDF)"
}
case "$1" in start) start "$2";; stop) stop;; restart) stop; start "$2";; *) echo "usage: $0 start|stop|restart [provider]";; esac

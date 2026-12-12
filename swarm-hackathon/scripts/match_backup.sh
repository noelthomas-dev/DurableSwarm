#!/usr/bin/env bash
# Consistent SQLite backups of the three team services (online .backup, safe while they run) into .local/backups/.
# Restore: docker compose stop <svc>; docker cp <file> <svc>:/data/<db>; delete <db>-wal/-shm; docker compose up -d --no-deps --no-build <svc>
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .local/backups
S=$(date +%Y%m%d-%H%M%S)
for p in mission-control:mission_control.db team-controller:controller.db agent-ops:agent_ops.db; do
  svc=${p%%:*}; db=${p#*:}
  if ! docker ps --format '{{.Names}}' | grep -qx "$svc"; then echo "skip $svc (not running)"; continue; fi
  docker exec "$svc" python3 -c "import sqlite3,glob;src=(glob.glob('/data/**/$db',recursive=True) or ['/data/$db'])[0];a=sqlite3.connect(src);b=sqlite3.connect('/tmp/bk.db');a.backup(b);b.close();print(src)"
  docker cp "$svc:/tmp/bk.db" ".local/backups/$svc-$S.db"
  echo "backed up $svc -> .local/backups/$svc-$S.db"
done
ls -la .local/backups | tail -5

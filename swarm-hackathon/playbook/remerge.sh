#!/usr/bin/env bash
# R10: re-merge the controller config and restart the controller on it (warm restart; missions resume).
#   playbook/remerge.sh              # controller.toml + .local/triage/payload.toml + match_overrides.toml + .local/triage/branch.toml
#   playbook/remerge.sh --check      # merge + validate only, no restart
set -euo pipefail
cd "$(dirname "$0")/.."
FILES=(team-sample/config/controller.toml .local/triage/payload.toml playbook/match_overrides.toml)
[ -f .local/triage/branch.toml ] && FILES+=(.local/triage/branch.toml)
python3 playbook/merge_config.py "${FILES[@]}" -o team-sample/config/match.toml | grep -E '^(wrote|\[(payload|relaunch|rfp)\])' | cut -c1-220
[ "${1:-}" = "--check" ] && exit 0
CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build --force-recreate team-controller 2>&1 | tail -1
echo "remerge: team-controller recreated on config/match.toml ($(date +%T))"

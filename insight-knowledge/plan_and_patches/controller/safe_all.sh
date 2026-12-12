#!/usr/bin/env bash
# Emergency "safe all": duty 0 + disabled on every bus the controller knows. Run ON THE BOX (bin/dr .local/review/plan2/controller/safe_all.sh)
set -euo pipefail
ASMS=$(curl -s localhost:8410/v1/status | jq -c '[.missions[].data.payload_asm | select(. != null)]')
ACTS=$(jq -nc --argjson a "$ASMS" '[$a[] | {kind:"set_policy", assembly_id:., enabled:false, duty_cycle:0.0}]')
exec "$(dirname "$0")/../../../../playbook/plan.sh" "safe-all-$(date +%H%M%S)" "$ACTS" "${1:?approved_by}"

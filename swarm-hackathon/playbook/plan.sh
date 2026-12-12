#!/usr/bin/env bash
# Send a human-approved one-off plan through the controller (the ONLY way to send a game action by hand; R11).
#   playbook/plan.sh <plan_id> '<actions JSON array>' [approved_by]
#   playbook/plan.sh repay-2 '[{"kind":"repay_credit","amount":500000}]' captain
# plan_id must be new each time (it is the idempotency root). Prints the controller's reply; watch the timeline.
set -euo pipefail
ID=${1:?plan_id}; ACTS=${2:?actions JSON array}; WHO=${3:-captain}
echo "$ACTS" | jq -e 'type=="array" and length>0 and all(.[]; has("kind"))' >/dev/null || { echo "plan: actions must be a JSON array of {kind:...}" >&2; exit 2; }
BODY=$(jq -n --arg id "$ID" --arg who "$WHO" --argjson acts "$ACTS" \
  '{plan_id:$id, mission_id:"ops", approval:{required:true, approved_by:$who},
    steps:[{step_name:"do", target_tick:null, preconditions:[], actions:$acts, confirm:{packet:"action_receipt", ok:true}}]}')
curl -sS -X POST -H "Authorization: Bearer ${CONTROLLER_HTTP_TOKEN:?}" -H content-type:application/json \
  "${TC_LOCAL:-http://localhost:8410}/v1/plans" -d "$BODY"; echo

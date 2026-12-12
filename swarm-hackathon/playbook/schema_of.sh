#!/usr/bin/env bash
# Print the /v1/schema entry for one action kind (or any key), e.g. playbook/schema_of.sh register_blueprint
set -euo pipefail
K=${1:?action kind}
curl -fsS -m 10 -H "Authorization: Bearer ${SPACERACE_API_TOKEN:?}" "${SPACERACE_API_URL:?}/v1/schema" > .local/schema.json
jq --arg k "$K" '[.. | objects | select((.properties?.kind?.const? // .properties?.kind?.default?) == $k) | {title, required, properties: (.properties | with_entries(.value |= ({type, const, enum, default} | with_entries(select(.value != null)))))}] | .[0]' .local/schema.json
echo "example:"; jq -c --arg k "$K" '[.. | objects | select(.kind? == $k)] | .[0]' .local/schema.json

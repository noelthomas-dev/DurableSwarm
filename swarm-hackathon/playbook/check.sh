#!/usr/bin/env bash
# One-shot match status for the T+0:01 / 0:04 / 0:07 checks (free endpoints only). Run from ~/swarm-hackathon:
#   set -a; . ./.env; set +a; playbook/check.sh
# Prints: ingestor state + seq lag (mission-control), home-hub propellant ask (catalog), our fuel batches and their cost
# (controller timeline), cash / revenue / orbit (whoami). Repeat it; compare the ask and the batch cost over time (U5).
URL=${SPACERACE_API_URL:?source .env first}; TOK=${SPACERACE_API_TOKEN:?}
MC=${MC_LOCAL:-http://localhost:8200}; TC=${TC_LOCAL:-http://localhost:8410}
HL=$(curl -s -m 5 "$URL/v1/health")
echo "== $(date +%T)  $(echo "$HL" | jq -r '"tick \(.tick) / \(.default_match_ticks // "?")  left \(if .default_match_ticks then (((.default_match_ticks - .tick) * (.tick_ms // 1000) / 60000) | floor | tostring) + " min" else "?" end)"' 2>/dev/null)"
H=$(curl -s -m 5 "$MC/api/health"); if [ -n "$H" ]; then echo "$H" | jq -c '(.ingestor // .) | {ingestor: .state, seq_lag, last_tick, unrecoverable_gaps}'
else echo "ingestor: mission-control NOT reachable at $MC"; fi
W=$(curl -s -m 5 -H "Authorization: Bearer $TOK" "$URL/v1/company/whoami")
HOME_SP=$(echo "$W" | jq -r '.home_spaceport_id')
sleep ${REV_WINDOW:-5}
W2=$(curl -s -m 5 -H "Authorization: Bearer $TOK" "$URL/v1/company/whoami")
echo "$W2" | jq -c '{tick, cash_usd, credit_debt: (.credit_debt // null), nev_whoami: .net_economic_value, compute_rev: .orbital_compute_revenue_usd, power_rev: .beamed_power_revenue_usd, reached_orbit: (.reached_orbit // null)}'
jq -n --argjson a "$W" --argjson b "$W2" '{rev_per_tick: (if ($b.tick - $a.tick) > 0 then ((($b.orbital_compute_revenue_usd + $b.beamed_power_revenue_usd) - ($a.orbital_compute_revenue_usd + $a.beamed_power_revenue_usd)) / ($b.tick - $a.tick) | floor) else null end), over_ticks: ($b.tick - $a.tick), note: "noisy over 5 s; REV_WINDOW=60 playbook/check.sh for a steadier reading"}' -c
F=$(curl -s -m 5 "$MC/api/fleet"); [ -n "$F" ] && echo "$F" | jq -r '.assemblies[] | select(((.blueprint_id // "") + " " + (.label // "")) | test("lifter|starter"; "i") | not) | "bus \(.label) @\(.node_id) link=\(.link_tier) power=\(.power_ratio) temp=\(.bus_temp_k)K health=\(.health) fault=\(.has_fault)  (power=0 right after deploy is normal; judge by rev_per_tick)"'
curl -s -m 10 --compressed -H "Authorization: Bearer $TOK" "$URL/v1/catalog" | jq -c --arg h "$HOME_SP" \
  '(.spot_prices_by_hub[$h] // .spot_prices_by_hub.earth // (.spot_prices_by_hub | to_entries[0].value)) as $p | {hub: $h, lox_ask: $p.lox.ask, lch4_ask: $p.lch4.ask, lh2_ask: $p.lh2.ask, catalog_tick: .tick}'
LB=$(curl -s -m 5 "$MC/api/leaderboard"); [ -n "$LB" ] && echo "$LB" | jq -r '(.latest // []) as $l | ($l | map(select(.me==1))[0]) as $me
  | "rank \($me.rank // "?")/\($l|length) nev $\(($me.nev // 0)|floor)  top: " + ([$l[:5][] | "\(.name[:14])=$\((.nev/1e6*10|floor)/10)M"] | join(" ")) + "  in-orbit: \([$l[]|select(.reached_orbit==1)]|length)"' 2>/dev/null
T=$(curl -s -m 5 "$TC/v1/timeline"); [ -n "$T" ] || { echo "controller: NOT reachable at $TC"; exit 0; }
echo "$T" | jq -r '.timeline[] | select(.kind=="mission" or .kind=="hold" or .kind=="warn" or .kind=="rfp" or .kind=="policy") | "\(.tick) \(.kind) \(.msg)"' | tail -8
echo "$T" | jq -r '.timeline as $t | [range(1; $t|length) | select($t[.].kind=="mission" and ($t[.].msg|test("-> FUELED")))]
  | .[] as $i | "fuel batch: \($t[$i].msg|split(":")[0]) cost ~$\(((($t[$i-1].cash // 0) - ($t[$i].cash // 0)) | floor)) (approx: cash delta around FUELED)"' 2>/dev/null

---
name: rfp-desk
description: Read the live RFP market, decide with the Captain whether to turn on the controller's deterministic RFP bidder, tune its asks against a competent field, and track awards, deliveries and bonds. Use at T+10, after every award, and when an RFP deadline is near (R4).
---

# rfp-desk

The controller bids, never an LLM (LLM cards arrive 10–30 ticks late for 10–30 tick windows). Our job: decide whether it bids, how aggressively, and check outcomes.

## 1. Read the market (T+10)

```bash
bin/dr 'curl -s -H "Authorization: Bearer $SPACERACE_API_TOKEN" "$SPACERACE_API_URL/v1/rfps" | jq -c ".rfps[] | select(.status==\"open\") | {rfp_id,kind,node_id,quantity,ceiling_usd,bid_count,bid_deadline_tick,delivery_deadline_tick}" | head -20'
bin/dr 'curl -s -H "Authorization: Bearer $SPACERACE_API_TOKEN" "$SPACERACE_API_URL/v1/rfps" | jq "[.rfps[] | .kind] | group_by(.) | map({kind: .[0], n: length})"'
```

What the bidder can fly: node altitude ≤ 1,000 km (LEO/SSO), zero plane change from our pad, quantity ≤ `max_mass_t` (13.5 t), delivery deadline ≥ bid deadline + 60 ticks, and one of these kinds (`[rfp] kinds`):

- `orbital_delivery` (default ON): MOCK's invented kind, "deliver a payload to a node". Settled on MOCK when our vehicle arrives.
- `commodity_delivery` (supported, default OFF): the real docs' leg kind (`node_id`, `commodity`, `quantity`). The controller buys the RFP's own commodity at home and launches it as cargo; RFPs for commodities our home hub does not sell are skipped. **Unknown: whether cargo from a surface launch lands in the node's inventory** (MOCK: it stays aboard after an ascent; only orbital transfers unload). Before turning it on, check the real server's `/docs/actions` and `/v1/schema` for how cargo is unloaded or delivered (an `unload`/`deliver` action, or a note on `launch_transit` cargo), and the receipt/event text of our first arrival. If cargo is not delivered by arriving, leave it off: we would lose the bond and the flight.
- `sustained_power`, `relay_coverage`, `body_survey`: need modules and programs we have not built. A code task: tell the Captain the count and ceilings before proposing it.

**Flyable = all of the above at once.** A `commodity_delivery` above `max_mass_t` (13.5 t) is not flyable. Count flyable open RFPs first: if zero, the bidder stays off and there is nothing to decide; say "0 flyable of N open (kinds: …)" and check again at T+20 and T+30.

To enable commodity deliveries: `[rfp] kinds = ["orbital_delivery", "commodity_delivery"]` in `playbook/match_overrides.toml`, sync, remerge.

## 2. Defaults (bidder ON from T+0)

The bidder ships enabled: it never bids before our own first orbit and logs every decision (`bid …`, `skip <id> …: <why>`, `REJECTED by the server: <why>`, `bidder paused: the next bus is affordable …`). The bond (10% of the ask) is taken from CASH, so the bidder draws the shortfall in the same batch (rehearsal found this). Turn it OFF only if bids are rejected for a reason we cannot fix, or the Captain wants all cash on buses. Defaults in `playbook/match_overrides.toml`: `enabled = true`, `max_bidders = 0` (uncontested only), `max_open = 1`, asks 0.83 × ceiling uncontested / 0.63 contested; `min_margin_usd = 150000` is the config.py default (not overridden). Then `bin/sync` and `bin/dr playbook/remerge.sh`.

Why these numbers (competent field): with N bidders the equilibrium headroom is ~(ceiling − cost)/N, so contested RFPs are thin. Rivals in the prepared-rival SIM asked 0.85–0.95 uncontested and 0.65–0.80 against 1–2 rivals, all at the deadline. We bid at the deadline too (`bid_at_ticks_left = 3`), $1,777 below the rounded ask (`ask_tie_undercut_usd`) because simultaneous late bidders see `bid_count` 0 and tie at round numbers (mirror match: 11 of 58 RFPs had two of our copies bidding), only after our own orbit, only when the margin covers fuel + 40% of the lifter + cargo, and never while the next bus is affordable within 10 minutes (buses first).

## 3. After each award

```bash
bin/dr "curl -s localhost:8410/v1/timeline | jq -r '.timeline[] | select(.kind==\"rfp\") | \"\(.tick) \(.msg)\"' | tail -10"
bin/dr 'curl -s -H "Authorization: Bearer $SPACERACE_API_TOKEN" "$SPACERACE_API_URL/v1/rfps" | jq -c ".rfps[] | select(.my_bid != null or .winner_company_id != null) | {rfp_id,status,my_bid,winner_company_id,award_usd,delivery_deadline_tick}" | tail -10'
```

The server's RFP list can drop old RFPs (rehearsal: settled awards vanished from /v1/rfps); the controller timeline's `rfp` lines are the durable record. Record: did we win at our ask (award rule: lowest ask?), was the bond returned, did the delivery settle when the flight arrived (U3: does cargo need to be unloaded? MOCK: it stays aboard and still settles). After one clean award + settlement, recommend `max_bidders = 2`, `max_open = 2` at T+60.

## 4. Deadline risk (R4)

If a won RFP's delivery deadline is < 40 ticks away and its mission is not LAUNCHED (timeline `rfp-<id>`), tell the Captain: fly if the remaining states fit (~10 ticks from FUELED to ARRIVED in clear weather), otherwise accept the bond loss. Never override weather to make a deadline.

## 5. Never

Bid by hand, bid on a kind the controller cannot fly, bid at the 35% floor, or react to a rival's comms about an RFP.

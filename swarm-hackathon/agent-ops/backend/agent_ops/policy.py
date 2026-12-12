"""Approval policy (reports/agent-orchestration-spec.md s6). Computed by the service; the LLM's opinion is ignored.

Classes, weakest to strongest:  auto < coordinator < human < never
  auto         executor may run it immediately (logged)
  coordinator  the coordinator may approve, humans are notified
  human        any ONE teammate must approve
  never        human with a typed confirmation ("CONFIRM"); never automated
A card/plan takes the strongest class over its actions, raised to `human` when downside < -$500k.
"""
from __future__ import annotations

ORDER = {"auto": 0, "coordinator": 1, "human": 2, "never": 3}

NEVER_KINDS = {"delete_blueprint", "delete_flight_software", "delete_site_autonomy", "scrap_assembly"}
AUTO_KINDS = {"cancel_market_order", "cancel_listing", "cancel_p2p_proposal", "cancel_queued_command", "repay_credit"}
COORD_KINDS = {"publish_service_listing", "set_utility_tariff", "set_earth_pad_tariff", "accept_p2p_contract",
               "claim_consortium_leg", "set_peering_policy"}
# Everything else (launch_transit, draw_credit, build_*, bind/upload software, propose_consortium,
# set_trusted_peers, refuel, transfers, ...) defaults to human.


def strongest(classes) -> str:
    best = "auto"
    for c in classes:
        if ORDER[c] > ORDER[best]:
            best = c
    return best


def classify_action(a: dict, pol: dict, ref: dict | None = None) -> tuple[str, str]:
    """Return (class, reason). `ref` may carry reference prices {(node, commodity): mid} and rfp bond info."""
    ref = ref or {}
    kind = a.get("kind", "?")
    if a.get("weather_override"):
        return "never", "weather_override is never automated (typed confirmation)"
    if kind in NEVER_KINDS:
        return "never", f"{kind} needs a typed confirmation"
    if kind == "launch_transit":
        return "human", "every launch_transit needs a human"
    if kind == "draw_credit":
        return "human", "credit draws need a human"
    if kind == "propose_consortium":
        return "human", "consortium proposals need a human"
    if kind in ("upload_flight_software", "bind_flight_software", "upload_site_autonomy", "bind_site_autonomy"):
        return "human", "new software on a live vehicle needs a human"
    if kind in ("build_assembly", "build_earth_pad", "commission_shipyard_build"):
        return "human", f"{kind}: cost not provably <= ${pol.get('build_human_threshold_usd', 250000):,.0f}"
    if kind in AUTO_KINDS:
        return "auto", f"{kind} is auto-class (cancel/repay)"
    if kind == "send_comms":
        body = str(a.get("body", ""))
        if any(body.startswith(p) for p in pol.get("approved_comms_prefixes", [])):
            return "auto", "send_comms from an approved template"
        return "coordinator", "free-text comms: coordinator"
    if kind in ("post_market_order", "spot_trade"):
        qty = abs(float(a.get("quantity", a.get("delta_tonnes", 0)) or 0))
        if qty > float(pol.get("auto_max_tonnes", 50)):
            return "human", f"{kind} {qty:g} t > {pol.get('auto_max_tonnes', 50)} t"
        price = a.get("limit_price") or a.get("max_unit_price")
        mid = ref.get("mids", {}).get((a.get("node_id"), a.get("commodity")))
        if kind == "post_market_order" and price is not None and mid:
            if abs(float(price) / mid - 1) > float(pol.get("auto_price_band", 0.10)):
                return "coordinator", f"price {price} outside +-{pol.get('auto_price_band', 0.1):.0%} of mid {mid:.0f}"
            return "auto", f"<= {pol.get('auto_max_tonnes', 50)} t inside the price band"
        if kind == "spot_trade":
            return "auto", f"spot trade <= {pol.get('auto_max_tonnes', 50)} t"
        return "coordinator", "no reference price to check the band"
    if kind == "submit_rfp_bid":
        ask = float(a.get("ask_payout", 0) or 0)
        bond_pct = ref.get("rfp_bond_pct", {}).get(a.get("rfp_id"))
        if bond_pct is None:
            return "human", "RFP bond unknown"
        bond = ask * float(bond_pct) / (100.0 if bond_pct > 1 else 1.0)
        if bond <= float(pol.get("rfp_bond_coordinator_max_usd", 10000)):
            return "coordinator", f"RFP bond ${bond:,.0f} <= ${pol.get('rfp_bond_coordinator_max_usd', 10000):,.0f}"
        return "human", f"RFP bond ${bond:,.0f} > ${pol.get('rfp_bond_coordinator_max_usd', 10000):,.0f}"
    if kind in COORD_KINDS:
        return "coordinator", f"{kind}: coordinator class"
    return "human", f"{kind}: default human"


def classify(actions: list[dict], estimate: dict | None, pol: dict, ref: dict | None = None) -> tuple[str, str]:
    if not actions:
        cls, reason = "human", "no concrete actions: a human decides"
    else:
        results = [classify_action(a, pol, ref) for a in actions]
        cls = strongest(c for c, _ in results)
        reason = next(r for c, r in results if c == cls)
    down = float((estimate or {}).get("downside_usd") or 0)
    if down < float(pol.get("human_downside_usd", -500000)) and ORDER[cls] < ORDER["human"]:
        cls, reason = "human", f"downside ${down:,.0f} worse than ${pol.get('human_downside_usd', -500000):,.0f}"
    return cls, reason


def standing_order_allows(order: dict, actions: list[dict], uses_last_hour: int) -> str | None:
    """None if every action fits the envelope; else why not. Orders never authorize `never` actions."""
    if not order.get("enabled"):
        return "disabled"
    if uses_last_hour >= int(order.get("max_per_hour", 0) or 0):
        return "rate limit reached"
    kinds = set(order.get("allowed_kinds") or [])
    bounds = order.get("param_bounds") or {}
    for a in actions:
        k = a.get("kind")
        if k not in kinds:
            return f"{k} not in the order's allowed kinds"
        if a.get("weather_override") or k in NEVER_KINDS:
            return f"{k} can never be authorized by a standing order"
        for field, (lo, hi) in bounds.get(k, {}).items():
            v = a.get(field)
            if v is None:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                return f"{k}.{field} not numeric"
            if (lo is not None and fv < lo) or (hi is not None and fv > hi):
                return f"{k}.{field}={v} outside [{lo}, {hi}]"
    return None

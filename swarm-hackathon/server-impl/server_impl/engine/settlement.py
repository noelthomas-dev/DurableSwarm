"""Per-tick settlement of RFPs, bilateral P2P contracts and consortiums.

Documented: sealed-bid reverse auctions close on hard tick deadlines, 10% performance bond,
RFP awards and contract settlements are announced as `event` packets.
INVENTED: lowest ask wins (ties -> earliest bid); a winner that fulfils before delivery_deadline_tick
receives ask_payout + bond, otherwise the bond is forfeited; fulfilment tests per RFP kind are listed
in `_rfp_fulfilled`; consortium legs are tested with the same rules and the sponsor bounty is split by share_bps.
"""

from __future__ import annotations

from .actions.common import module_count, take_inventory
from .world import ActionError, World


def _refund_bond(world: World, bid: dict) -> None:
    co = world.companies.get(bid["company_id"])
    if co:
        co.cash += bid["bond"]
        co.escrow_cash -= bid["bond"]


def _has_module_at(world, co, node, kinds) -> bool:
    for a in co.assemblies.values():
        if a.node_id == node and not a.in_transit and a.status != "wreck":
            if any(module_count(world, co, a, k) for k in kinds):
                return True
    return False


def _leg_fulfilled(world: World, company_id: str, spec: dict, since_tick: int, state: dict) -> bool:
    co = world.companies.get(company_id)
    if co is None:
        return False
    kind = spec["kind"]
    node = spec.get("node_id")
    if kind == "orbital_delivery":
        return any(a.node_id == node and not a.in_transit and a.status != "wreck" and getattr(a, "arrived_tick", -1) >= since_tick
                   for a in co.assemblies.values())
    if kind == "commodity_delivery":
        q = float(spec.get("quantity") or 0.0)
        com = spec.get("commodity")
        if co.inv(node).get(com, 0.0) + 1e-9 >= q:
            try:
                take_inventory(co, node, com, q)
            except ActionError:
                return False
            return True
        return False
    if kind == "body_survey":
        return co.survey_levels.get(node, 0) >= 1
    if kind in ("sustained_power", "relay_coverage"):
        mods = ("power_beamer", "solar_power_transmitter") if kind == "sustained_power" else ("comms_relay",)
        if _has_module_at(world, co, node, mods):
            state["streak"] = state.get("streak", 0) + 1
        else:
            state["streak"] = 0
        return state["streak"] >= int(spec.get("sustain_ticks") or 1)
    return False


def tick_rfps(world: World) -> None:
    for r in world.rfps.values():
        if r["status"] == "open" and world.tick >= r["bid_deadline_tick"]:
            bids = sorted(r["bids"].values(), key=lambda b: (b["ask_payout"], b["tick"]))
            if not bids:
                r["status"] = "expired"
                continue
            win = bids[0]
            r["status"] = "awarded"
            r["winner_company_id"] = win["company_id"]
            r["award_usd"] = win["ask_payout"]
            r["awarded_tick"] = world.tick
            for b in bids[1:]:
                _refund_bond(world, b)
                world.event(b["company_id"], "info", "rfp_lost", f"{r['rfp_id']} awarded to another bidder")
            world.event(win["company_id"], "info", "rfp_award",
                        f"Won {r['rfp_id']} ({r['title']}) at ${win['ask_payout']:,.0f}; deliver by tick {r['delivery_deadline_tick']}")
        elif r["status"] == "awarded":
            win = r["bids"][r["winner_company_id"]]
            if _leg_fulfilled(world, win["company_id"], r, r["awarded_tick"], r.setdefault("_state", {})):
                co = world.companies[win["company_id"]]
                co.cash += win["ask_payout"]
                co.contract_revenue_usd += win["ask_payout"]
                _refund_bond(world, win)
                r["status"] = "settled"
                r["settled_tick"] = world.tick
                world.event(co.company_id, "info", "rfp_settled", f"{r['rfp_id']} fulfilled: paid ${win['ask_payout']:,.0f} + bond")
            elif world.tick > r["delivery_deadline_tick"]:
                co = world.companies.get(win["company_id"])
                if co:
                    co.escrow_cash -= win["bond"]
                r["status"] = "failed"
                world.event(win["company_id"], "warning", "rfp_default", f"{r['rfp_id']} not delivered: bond ${win['bond']:,.0f} forfeited")


def complete_contract(world: World, c: dict) -> None:
    prop = world.companies.get(c["proposer_id"])
    cp = world.companies.get(c["counterparty_id"])
    if prop:
        prop.escrow_cash -= c["payment"]
    if cp:
        cp.cash += c["payment"]
        cp.contract_revenue_usd += c["payment"]
    c["status"] = "completed"
    c["completed_tick"] = world.tick
    for cid in (c["proposer_id"], c["counterparty_id"]):
        world.event(cid, "info", "contract_settled", f"{c['contract_id']} completed; ${c['payment']:,.0f} paid to {c['counterparty_id']}")


def on_contract_accepted(world: World, c: dict) -> None:
    t = c["terms"]
    prop = world.companies[c["proposer_id"]]
    cp = world.companies[c["counterparty_id"]]
    if t["kind"] == "software_license":
        src = cp.flight_programs.get(t["program_id"]) or cp.site_programs.get(t["program_id"])
        if src is None:
            raise ActionError(f"you do not own program {t['program_id']}")
        store = prop.flight_programs if src.kind == "flight" else prop.site_programs
        store[src.program_id] = src
        complete_contract(world, c)
    elif t["kind"] == "blueprint_license":
        bp = cp.blueprints.get(t["blueprint_id"])
        if bp is None:
            raise ActionError(f"you do not own blueprint {t['blueprint_id']}")
        prop.blueprints[bp["blueprint_id"]] = dict(bp)
        complete_contract(world, c)
    elif t["kind"] == "survey_data_transfer":
        lvl = cp.survey_levels.get(t["node_id"], 0)
        if lvl <= 0:
            raise ActionError(f"you have no survey data for {t['node_id']}")
        prop.survey_levels[t["node_id"]] = max(prop.survey_levels.get(t["node_id"], 0), lvl)
        complete_contract(world, c)


def on_cargo_transfer(world: World, from_id: str, to_id: str, node: str, cargo: dict) -> None:
    for c in world.contracts.values():
        if c["status"] != "active" or c["counterparty_id"] != from_id or c["proposer_id"] != to_id:
            continue
        t = c["terms"]
        target_node = t.get("node_id") if t["kind"] == "commodity_delivery" else t.get("to_node")
        if t["kind"] in ("commodity_delivery", "haulage") and target_node == node and t["commodity"] in cargo:
            c["progress"] = c.get("progress", 0.0) + cargo[t["commodity"]]
            if c["progress"] + 1e-9 >= float(t["quantity"]):
                complete_contract(world, c)


def tick_contracts(world: World) -> None:
    for c in world.contracts.values():
        if c["status"] != "active":
            continue
        t = c["terms"]
        if t["kind"] == "power_sla":
            cp = world.companies.get(c["counterparty_id"])
            if cp and _has_module_at(world, cp, t["node_id"], ("power_beamer", "solar_power_transmitter")):
                c["progress"] = c.get("progress", 0.0) + 1
                if c["progress"] >= max(1, int(t.get("sustain_ticks") or 1)):
                    complete_contract(world, c)
                    continue
        if c["expires_tick"] is not None and world.tick >= c["expires_tick"]:
            prop = world.companies.get(c["proposer_id"])
            if prop:
                prop.cash += c["payment"]
                prop.escrow_cash -= c["payment"]
            c["status"] = "defaulted"
            for cid in (c["proposer_id"], c["counterparty_id"]):
                world.event(cid, "warning", "contract_defaulted", f"{c['contract_id']} expired unfulfilled; escrow refunded")


def tick_consortiums(world: World) -> None:
    for c in world.consortiums.values():
        if c["status"] not in ("open", "active"):
            continue
        if c["status"] == "active":
            for leg in c["legs"]:
                if not leg["complete"] and leg.get("claimed_by"):
                    leg["complete"] = _leg_fulfilled(world, leg["claimed_by"], leg, c["created_tick"], leg.setdefault("_state", {}))
            if all(leg["complete"] for leg in c["legs"]):
                sponsor = world.companies.get(c["sponsor_id"])
                if sponsor:
                    sponsor.escrow_cash -= c["sponsor_bounty"]
                for leg in c["legs"]:
                    share = c["sponsor_bounty"] * int(leg["share_bps"]) / 10000.0
                    co = world.companies.get(leg["claimed_by"])
                    if co:
                        co.cash += share
                        co.contract_revenue_usd += share
                        world.event(co.company_id, "info", "consortium_paid", f"{c['consortium_id']} completed: ${share:,.0f}")
                c["status"] = "completed"
                continue
        if world.tick >= c["expires_tick"]:
            sponsor = world.companies.get(c["sponsor_id"])
            if sponsor:
                sponsor.cash += c["sponsor_bounty"]
                sponsor.escrow_cash -= c["sponsor_bounty"]
            c["status"] = "expired"

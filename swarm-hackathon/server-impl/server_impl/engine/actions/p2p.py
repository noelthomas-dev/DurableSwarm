"""P2P Utilities, Contracts, Consortiums & Comms (15 actions).

Documented: caps 24 listings / 16 open proposals / 16 power subscriptions per company; consortium
share_bps sums to 10000, default duration 1200 ticks; send_comms with no recipient goes to /v1/comms,
with a recipient becomes a dm_received packet.
INVENTED settlement rules (see engine/settlement.py): commodity_delivery/haulage complete when the
counterparty transfers (transfer_cargo) the quantity to the proposer at the node; power_sla completes when the
counterparty kept a powered power_beamer at the node for sustain_ticks; survey/software/blueprint licenses
complete immediately on acceptance by copying the item.
"""

from __future__ import annotations

from ..world import ActionError
from .common import add_inventory, dump, take_inventory, v

MAX_LISTINGS = 24
MAX_OPEN_PROPOSALS = 16
MAX_POWER_SUBS = 16
UTILITY_MODULES = ("propellant_tank", "power_beamer", "comms_relay", "landing_pad", "shipyard_core", "frame_shipyard",
                   "solar_power_transmitter")


def set_utility_tariff(world, co, a):
    from .common import modules_of
    asm = world.find_assembly(co, a.assembly_id)
    kinds = {k for k, _ in modules_of(co, asm)}
    if not kinds.intersection(UTILITY_MODULES):
        raise ActionError(f"{asm.assembly_id} has no depot/power_beamer/comms_relay/landing_pad/shipyard module")
    asm.tariff = dump(a.tariff)
    return {"summary": f"Published utility tariff on {asm.assembly_id} at {asm.node_id}: {asm.tariff}"}


def buy_depot_fuel(world, co, a):
    from .manufacturing import _load_tanks
    craft = world.find_assembly(co, a.spacecraft_id)
    found = world.find_any_assembly(a.depot_assembly_id)
    if found is None:
        raise ActionError(f"unknown depot '{a.depot_assembly_id}'")
    owner, depot = found
    if depot.node_id != craft.node_id:
        raise ActionError("depot is not co-located with spacecraft")
    tariff = depot.tariff or {}
    if not tariff.get("public_access") and owner.company_id != co.company_id and co.company_id not in owner.trusted_peers:
        raise ActionError("depot is not public")
    prop = v(a.propellant)
    from ...physics.constants import PROPELLANTS
    commodities = [prop] if prop not in PROPELLANTS else (["lox", PROPELLANTS[prop]["fuel"]] if PROPELLANTS[prop]["lox_frac"] > 0 else [PROPELLANTS[prop]["fuel"]])
    prices = tariff.get("depot_price_per_t") or {}
    bought = {}
    total = 0.0
    for com in commodities:
        price = prices.get(com)
        if price is None:
            raise ActionError(f"depot does not sell {com}")
        if price > float(a.max_unit_price):
            raise ActionError(f"depot price ${price:,.0f}/t for {com} exceeds max_unit_price")
        stock = depot.aux_tanks.get(com, 0.0) + owner.inv(depot.node_id).get(com, 0.0)
        if stock <= 1e-9:
            continue
        got = _load_tanks(craft, None, com, stock)
        if got <= 1e-9:
            continue
        cost = got * price
        if cost > co.cash:
            got = co.cash / price
            cost = got * price
        from_tank = min(got, depot.aux_tanks.get(com, 0.0))
        depot.aux_tanks[com] = depot.aux_tanks.get(com, 0.0) - from_tank
        if got - from_tank > 0:
            add_inventory(owner, depot.node_id, com, -(got - from_tank))
        co.cash -= cost
        owner.cash += cost
        owner.contract_revenue_usd += cost
        total += cost
        bought[com] = round(got, 3)
    if not bought:
        raise ActionError("nothing bought (depot empty or tanks full)")
    world.event(owner.company_id, "info", "depot_sale", f"{co.company_id} bought {bought} at {depot.assembly_id}: ${total:,.2f}")
    return {"summary": f"Bought {bought} from {depot.assembly_id} for ${total:,.2f}"}


def subscribe_power_grid(world, co, a):
    found = world.find_any_assembly(a.provider_assembly_id)
    if found is None:
        raise ActionError(f"unknown provider '{a.provider_assembly_id}'")
    owner, prov = found
    if float(a.max_kw) <= 0:
        co.power_subscriptions.pop(a.target_node, None)
        return {"summary": f"Unsubscribed {a.target_node} from power grid"}
    if len(co.power_subscriptions) >= MAX_POWER_SUBS and a.target_node not in co.power_subscriptions:
        raise ActionError("power subscription cap reached (16)")
    price = float((prov.tariff or {}).get("power_price_per_kwh") or 0.0)
    if price > float(a.max_price_per_kwh):
        raise ActionError(f"provider price ${price}/kWh exceeds max_price_per_kwh")
    co.power_subscriptions[a.target_node] = {"provider_company_id": owner.company_id,
                                             "provider_assembly_id": prov.assembly_id, "max_kw": float(a.max_kw),
                                             "max_price_per_kwh": float(a.max_price_per_kwh)}
    return {"summary": f"Subscribed {a.target_node} to {prov.assembly_id} up to {a.max_kw} kW at <= ${a.max_price_per_kwh}/kWh"}


def set_peering_policy(world, co, a):
    co.peering_policy = {"max_auto_relay_fee": float(a.max_auto_relay_fee), "max_auto_pad_fee": float(a.max_auto_pad_fee)}
    return {"summary": f"Peering policy: {co.peering_policy}"}


def publish_service_listing(world, co, a):
    mine = [x for x in world.listings.values() if x["company_id"] == co.company_id and x["status"] == "active"]
    if len(mine) >= MAX_LISTINGS:
        raise ActionError("service listing cap reached (24)")
    lid = world.new_id("lst")
    world.listings[lid] = {"listing_id": lid, "company_id": co.company_id, "company_name": co.name,
                           "service_kind": v(a.service_kind), "node_id": a.node_id, "destination_node": a.destination_node,
                           "unit_price": float(a.unit_price), "capacity": float(a.capacity), "description": a.description,
                           "status": "active", "created_tick": world.tick}
    return {"summary": f"Listed {v(a.service_kind)} at {a.node_id} ({lid})", "created_id": lid}


def cancel_listing(world, co, a):
    lst = world.listings.get(a.listing_id)
    if lst is None or lst["company_id"] != co.company_id:
        raise ActionError(f"unknown listing '{a.listing_id}'")
    lst["status"] = "cancelled"
    return {"summary": f"Cancelled listing {a.listing_id}"}


def propose_p2p_contract(world, co, a):
    if a.counterparty_id not in world.companies or a.counterparty_id == co.company_id:
        raise ActionError(f"invalid counterparty '{a.counterparty_id}'")
    open_props = [c for c in world.contracts.values() if c["proposer_id"] == co.company_id and c["status"] == "proposed"]
    if len(open_props) >= MAX_OPEN_PROPOSALS:
        raise ActionError("open bilateral proposal cap reached (16)")
    pay = float(a.payment)
    world.charge(co, pay, "contract escrow")
    co.escrow_cash += pay
    cid = world.new_id("ctr")
    world.contracts[cid] = {"contract_id": cid, "proposer_id": co.company_id, "counterparty_id": a.counterparty_id,
                            "terms": dump(a.terms), "payment": pay, "duration_ticks": int(a.duration_ticks),
                            "status": "proposed", "proposed_tick": world.tick, "accepted_tick": None,
                            "expires_tick": None, "progress": 0.0}
    world.event(a.counterparty_id, "info", "contract_proposed",
                f"{co.company_id} proposed {cid}: {dump(a.terms).get('kind')} for ${pay:,.0f}")
    return {"summary": f"Proposed {cid} to {a.counterparty_id} (${pay:,.0f} escrowed)", "created_id": cid}


def accept_p2p_contract(world, co, a):
    from ..settlement import on_contract_accepted
    c = world.contracts.get(a.contract_id)
    if c is None or c["counterparty_id"] != co.company_id:
        raise ActionError(f"unknown contract '{a.contract_id}' for this company")
    if c["status"] != "proposed":
        raise ActionError(f"{a.contract_id} is {c['status']}")
    c["status"] = "active"
    c["accepted_tick"] = world.tick
    c["expires_tick"] = world.tick + c["duration_ticks"]
    on_contract_accepted(world, c)
    world.event(c["proposer_id"], "info", "contract_accepted", f"{co.company_id} accepted {a.contract_id}")
    return {"summary": f"Accepted {a.contract_id} (status {c['status']})"}


def cancel_p2p_proposal(world, co, a):
    c = world.contracts.get(a.contract_id)
    if c is None or c["proposer_id"] != co.company_id:
        raise ActionError(f"unknown contract '{a.contract_id}'")
    if c["status"] != "proposed":
        raise ActionError(f"{a.contract_id} is {c['status']} (only proposals can be cancelled)")
    co.cash += c["payment"]
    co.escrow_cash -= c["payment"]
    c["status"] = "cancelled"
    return {"summary": f"Cancelled proposal {a.contract_id}; ${c['payment']:,.0f} refunded"}


def propose_consortium(world, co, a):
    legs = [dump(x) for x in a.legs]
    if sum(int(x["share_bps"]) for x in legs) != 10000:
        raise ActionError("share_bps across legs must sum to 10000")
    bounty = float(a.sponsor_bounty or 0.0)
    if a.target_rfp_id and a.target_rfp_id not in world.rfps:
        raise ActionError(f"unknown target_rfp_id '{a.target_rfp_id}'")
    if bounty:
        world.charge(co, bounty, "consortium sponsor bounty")
        co.escrow_cash += bounty
    cid = world.new_id("cons")
    for x in legs:
        x.setdefault("assigned_company_id", None)
        x["claimed_by"] = x.get("assigned_company_id") if x.get("assigned_company_id") == co.company_id else None
        x["complete"] = False
    world.consortiums[cid] = {"consortium_id": cid, "title": a.title, "sponsor_id": co.company_id, "legs": legs,
                              "target_rfp_id": a.target_rfp_id, "sponsor_bounty": bounty, "status": "open",
                              "created_tick": world.tick, "expires_tick": world.tick + int(a.duration_ticks)}
    world.comms.append({"tick": world.tick, "sender_id": co.company_id, "topic": "consortium",
                        "body": f"{co.name} proposed consortium {cid}: {a.title} ({len(legs)} legs, bounty ${bounty:,.0f})"})
    return {"summary": f"Proposed consortium {cid} with {len(legs)} legs", "created_id": cid}


def claim_consortium_leg(world, co, a):
    c = world.consortiums.get(a.consortium_id)
    if c is None or c["status"] not in ("open", "active"):
        raise ActionError(f"unknown or closed consortium '{a.consortium_id}'")
    if a.leg_index >= len(c["legs"]):
        raise ActionError("leg_index out of range")
    leg = c["legs"][a.leg_index]
    if leg.get("claimed_by"):
        raise ActionError(f"leg {a.leg_index} already claimed by {leg['claimed_by']}")
    if leg.get("assigned_company_id") and leg["assigned_company_id"] != co.company_id:
        raise ActionError(f"leg {a.leg_index} is assigned to {leg['assigned_company_id']}")
    leg["claimed_by"] = co.company_id
    if all(x.get("claimed_by") for x in c["legs"]):
        c["status"] = "active"
    return {"summary": f"Claimed leg {a.leg_index} of {a.consortium_id}"}


def set_trusted_peers(world, co, a):
    if a.trusted_companies is not None:
        co.trusted_peers = set(a.trusted_companies)
    if a.allow_all_transfers is not None:
        co.allow_all_transfers = bool(a.allow_all_transfers)
    return {"summary": f"Trusted peers: {sorted(co.trusted_peers)} allow_all_transfers={co.allow_all_transfers}"}


def transfer_cargo(world, co, a):
    from ..settlement import on_cargo_transfer
    dst = world.companies.get(a.to_company_id)
    if dst is None:
        raise ActionError(f"unknown company '{a.to_company_id}'")
    node = world.resolve_spaceport(co, a.node_id)
    cargo = {v(k): float(t) for k, t in (a.cargo or {}).items()}
    for com, t in cargo.items():
        if co.inv(node).get(com, 0.0) + 1e-9 < t:
            raise ActionError(f"insufficient {com} at {node}")
    kits = []
    for kref in a.kits or []:
        k = co.kits.get(kref)
        if k is None or k.node_id != node:
            raise ActionError(f"kit '{kref}' not at {node}")
        kits.append(k)
    for com, t in cargo.items():
        take_inventory(co, node, com, t)
        add_inventory(dst, node, com, t)
    for k in kits:
        del co.kits[k.kit_id]
        k.company_id = dst.company_id
        dst.kits[k.kit_id] = k
        if k.blueprint_id in co.blueprints and k.blueprint_id not in dst.blueprints:
            dst.blueprints[k.blueprint_id] = dict(co.blueprints[k.blueprint_id])
    on_cargo_transfer(world, co.company_id, dst.company_id, node, cargo)
    world.event(dst.company_id, "info", "cargo_received", f"{co.company_id} transferred {cargo} + {len(kits)} kits at {node}")
    return {"summary": f"Transferred {cargo} and {len(kits)} kits to {dst.company_id} at {node}"}


def transfer_power(world, co, a):
    src = world.find_assembly(co, a.from_assembly_id)
    dst_co = co
    if a.to_company_id and a.to_company_id != co.company_id:
        dst_co = world.companies.get(a.to_company_id)
        if dst_co is None:
            raise ActionError(f"unknown company '{a.to_company_id}'")
    dst = world.find_assembly(dst_co, a.to_assembly_id)
    if src.node_id != dst.node_id:
        raise ActionError("assemblies are not co-located")
    kwh = min(float(a.kwh), src.battery_kwh, max(0.0, dst.battery_cap_kwh - dst.battery_kwh))
    if kwh <= 0:
        raise ActionError("no energy transferable (empty source or full destination)")
    src.battery_kwh -= kwh
    dst.battery_kwh += kwh
    return {"summary": f"Transferred {kwh:.1f} kWh {src.assembly_id} -> {dst.assembly_id}"}


def send_comms(world, co, a):
    mid = world.new_id("msg")
    if a.recipient_id:
        if a.recipient_id not in world.companies:
            raise ActionError(f"unknown recipient '{a.recipient_id}'")
        world.emit(a.recipient_id, "dm_received", {"id": mid, "tick": world.tick, "sender_id": co.company_id,
                                                   "recipient_id": a.recipient_id, "topic": a.topic, "body": a.body})
        return {"summary": f"DM {mid} sent to {a.recipient_id}", "created_id": mid}
    world.comms.append({"id": mid, "tick": world.tick, "sender_id": co.company_id, "sender_name": co.name,
                        "topic": a.topic, "body": a.body})
    return {"summary": f"Broadcast {mid} on /v1/comms", "created_id": mid}


HANDLERS = {
    "set_utility_tariff": set_utility_tariff,
    "buy_depot_fuel": buy_depot_fuel,
    "subscribe_power_grid": subscribe_power_grid,
    "set_peering_policy": set_peering_policy,
    "publish_service_listing": publish_service_listing,
    "cancel_listing": cancel_listing,
    "propose_p2p_contract": propose_p2p_contract,
    "accept_p2p_contract": accept_p2p_contract,
    "cancel_p2p_proposal": cancel_p2p_proposal,
    "propose_consortium": propose_consortium,
    "claim_consortium_leg": claim_consortium_leg,
    "set_trusted_peers": set_trusted_peers,
    "transfer_cargo": transfer_cargo,
    "transfer_power": transfer_power,
    "send_comms": send_comms,
}

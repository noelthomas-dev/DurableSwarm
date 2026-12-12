"""Manufacturing, Fueling, Lifecycle & Docking (10 actions).

Documented: cash builds only at Earth spaceports scaled by manufacturing_cost_mult;
recovered booster core gives -62% on Stage 1's share; insured = +8% premium and 45% RUD payout;
caps 512 assemblies / 60 stowed kits; scrap wrecks (health <= 0.05) yield 0.35 * dry_mass metals.
INVENTED: healthy scrap yield (0.50 metals + 0.30 structural_parts per dry tonne), repair pricing
(Earth: 25% of build cost x damage; off-Earth: 0.10 t structural_parts per dry tonne x damage),
repack threshold health >= 0.90, off-Earth fabrication needs an operational shipyard_core or
fabricator assembly at the node and the blueprint BOM in node inventory.
"""

from __future__ import annotations

import asyncio

from ...physics.constants import PROPELLANTS
from ..state import Kit
from ..world import ActionError
from .common import (add_inventory, dry_mass_t, module_count, require_idle, take_inventory, v)

MAX_ASSEMBLIES = 512
MAX_KITS = 60
BOOSTER_DISCOUNT = 0.62
INSURANCE_PREMIUM = 0.08
PROP_FIELDS = {"lox_tonnes": "lox", "lh2_tonnes": "lh2", "rp1_tonnes": "rp1", "lch4_tonnes": "lch4",
               "xenon_tonnes": "xenon"}


def _bom(world, bp) -> dict:
    if bp.get("bom"):
        return dict(bp["bom"])
    dry = float(bp.get("dry_mass_t", 0.0))
    return {"structural_parts": round(dry * 0.7, 3), "metals": round(dry * 0.2, 3), "avionics": round(dry * 0.1, 3)}


def build_assembly(world, co, a):
    bp = world.blueprint(co, a.blueprint_id)
    node_id = world.resolve_spaceport(co, a.node_id)
    if world.node(node_id) is None:
        raise ActionError(f"unknown node '{node_id}'")
    packed = bool(getattr(a, "packed", False))
    if not packed and len(co.assemblies) >= MAX_ASSEMBLIES:
        raise ActionError("assembly cap reached (512)")
    if packed and len(co.kits) >= MAX_KITS:
        raise ActionError("stowed kit cap reached (60)")
    local = bool(getattr(a, "use_local_fabrication", False))
    label = getattr(a, "label", None)
    summary_cost = ""
    if not local:
        if not world.is_earth_surface(node_id):
            raise ActionError("cash builds are restricted to Earth spaceports; off-Earth builds need use_local_fabrication: true")
        sp = world.spaceports[node_id]
        base = float(bp.get("build_cost_usd", 0.0)) * float(sp.get("manufacturing_cost_mult", 1.0))
        cost = base
        booster_used = False
        cores = co.recovered_boosters.get(node_id, [])
        if bp["blueprint_id"] in cores and bp.get("stages"):
            cost -= base * float(bp.get("stage1_cost_share", 0.0)) * BOOSTER_DISCOUNT
            booster_used = True
        if getattr(a, "insured", False):
            cost *= 1.0 + INSURANCE_PREMIUM
        world.charge(co, cost, "build")
        if booster_used:
            cores.remove(bp["blueprint_id"])
        summary_cost = f" for ${cost:,.0f}" + (" (recovered booster -62% S1)" if booster_used else "")
    else:
        if world.is_earth_surface(node_id):
            raise ActionError("use_local_fabrication requires an off-Earth node with a shipyard/fabricator")
        fab = [x for x in co.assemblies.values() if x.node_id == node_id and not x.in_transit and x.status != "wreck"
               and (module_count(world, co, x, "shipyard_core") or module_count(world, co, x, "fabricator"))]
        if not fab:
            raise ActionError(f"no operational shipyard_core/fabricator at {node_id}")
        if bp.get("vacuum_only") is False and world.node(node_id).get("kind") not in ("surface", "asteroid_surface"):
            pass
        bom = _bom(world, bp)
        for com, t in bom.items():
            if co.inv(node_id).get(com, 0.0) + 1e-9 < t:
                raise ActionError(f"local BOM short: need {t:.2f} t {com} at {node_id}")
        for com, t in bom.items():
            take_inventory(co, node_id, com, t)
        summary_cost = " from local BOM ($0)"
    if packed:
        kid = world.new_id("kit")
        co.kits[kid] = Kit(kit_id=kid, company_id=co.company_id, label=(label or kid)[:64], blueprint_id=bp["blueprint_id"],
                           node_id=node_id, mass_t=float(bp.get("dry_mass_t", 1.0)),
                           build_cost_usd=float(bp.get("build_cost_usd", 0.0)))
        return {"summary": f"Built packed PayloadKit {kid} ({bp['name']}) at {node_id}{summary_cost}", "created_id": kid}
    asm = world.make_assembly(co, bp, node_id, label=label)
    asm.insured = bool(getattr(a, "insured", False))
    co.assemblies[asm.assembly_id] = asm
    return {"summary": f"Built {asm.assembly_id} ({bp['name']}) at {node_id}{summary_cost}", "created_id": asm.assembly_id}


def _find_kit(co, ref):
    if ref in co.kits:
        return co.kits[ref]
    for k in co.kits.values():
        if k.label == ref:
            return k
    raise ActionError(f"unknown kit '{ref}'")


def deploy_kit(world, co, a):
    kit = _find_kit(co, a.kit_id)
    node = kit.node_id
    if node.startswith("assembly:"):
        host = co.assemblies.get(node.split(":", 1)[1])
        if host is None or host.in_transit:
            raise ActionError("kit's host assembly is in transit or missing")
        node = host.node_id
        if kit.kit_id in host.kits:
            host.kits.remove(kit.kit_id)
    bp = world.blueprint(co, kit.blueprint_id)
    asm = world.make_assembly(co, bp, node, label=getattr(a, "label", None) or kit.label)
    co.assemblies[asm.assembly_id] = asm
    del co.kits[kit.kit_id]
    return {"summary": f"Deployed kit {kit.kit_id} as {asm.assembly_id} at {node}", "created_id": asm.assembly_id}


def repack_assembly(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    require_idle(asm)
    if asm.health < 0.90:
        raise ActionError(f"health {asm.health:.2f} too low to repack (needs >= 0.90)")
    if len(co.kits) >= MAX_KITS:
        raise ActionError("stowed kit cap reached (60)")
    kid = world.new_id("kit")
    co.kits[kid] = Kit(kit_id=kid, company_id=co.company_id, label=asm.label, blueprint_id=asm.blueprint_id,
                       node_id=asm.node_id, mass_t=dry_mass_t(co, asm), build_cost_usd=asm.build_cost_usd)
    del co.assemblies[asm.assembly_id]
    return {"summary": f"Repacked {asm.assembly_id} into kit {kid} at {asm.node_id}", "created_id": kid}


def scrap_assembly(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    if asm.in_transit:
        raise ActionError(f"{asm.assembly_id} is in transit")
    dry = dry_mass_t(co, asm)
    if asm.health <= 0.05 or asm.status == "wreck":
        add_inventory(co, asm.node_id, "metals", 0.35 * dry)
        yields = f"{0.35 * dry:.2f} t metals"
    else:
        add_inventory(co, asm.node_id, "metals", 0.50 * dry)
        add_inventory(co, asm.node_id, "structural_parts", 0.30 * dry)
        yields = f"{0.5 * dry:.2f} t metals + {0.3 * dry:.2f} t structural_parts"
    for com, t in asm.cargo.items():
        add_inventory(co, asm.node_id, com, t)
    del co.assemblies[asm.assembly_id]
    return {"summary": f"Scrapped {asm.assembly_id} at {asm.node_id}: {yields}"}


def repair_assembly(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    require_idle(asm)
    damage = max(0.0, 1.0 - asm.health)
    if damage <= 1e-6:
        return {"summary": f"{asm.assembly_id} already at full health"}
    if world.is_earth_surface(asm.node_id):
        cost = round(0.25 * asm.build_cost_usd * damage, 2)
        world.charge(co, cost, "pad repair")
        how = f"${cost:,.2f} pad rate"
    else:
        need = 0.10 * dry_mass_t(co, asm) * damage
        take_inventory(co, asm.node_id, "structural_parts", need)
        how = f"{need:.2f} t structural_parts"
    asm.health = 1.0
    asm.has_fault = False
    asm.status = "idle"
    return {"summary": f"Repaired {asm.assembly_id} to 100% ({how})"}


def _load_tanks(asm, bp_stages, commodity: str, tonnes: float) -> float:
    """Load up to `tonnes` of commodity into stage tanks then aux tanks; return tonnes loaded."""
    left = tonnes
    for i in range(asm.stage_idx, len(asm.tanks)):
        if left <= 1e-9:
            break
        tank = asm.tanks[i]
        p = PROPELLANTS[tank.propellant]
        if commodity == "lox":
            share = p["lox_frac"]
        elif commodity == p["fuel"]:
            share = 1.0 - p["lox_frac"]
        else:
            continue
        cap = tank.capacity_t * share
        room = cap - tank.loaded.get(commodity, 0.0)
        if room <= 1e-9:
            continue
        put = min(room, left)
        tank.loaded[commodity] = tank.loaded.get(commodity, 0.0) + put
        left -= put
    if left > 1e-9 and asm.aux_capacity_t > 0:
        room = asm.aux_capacity_t - sum(asm.aux_tanks.values())
        put = max(0.0, min(room, left))
        if put > 0:
            asm.aux_tanks[commodity] = asm.aux_tanks.get(commodity, 0.0) + put
            left -= put
    return tonnes - left


def refuel_assembly(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    require_idle(asm)
    bp = co.blueprints.get(asm.blueprint_id, {})
    src = None
    if getattr(a, "from_assembly_id", None):
        src = world.find_assembly(co, a.from_assembly_id)
        if src.node_id != asm.node_id:
            raise ActionError("from_assembly_id is not co-located")
    req = {com: float(getattr(a, f, None) or 0.0) for f, com in PROP_FIELDS.items()}
    if not any(t > 0 for t in req.values()):
        raise ActionError("no propellant quantities given")
    node = asm.node_id
    loaded = {}
    for com, t in req.items():
        if t <= 0:
            continue
        if src is None:
            avail = co.inv(node).get(com, 0.0)
        else:
            avail = src.aux_tanks.get(com, 0.0)
        t_eff = min(t, avail)
        if t_eff <= 1e-9:
            raise ActionError(f"no {com} available at {node}" + (f" in {src.assembly_id}" if src else " node inventory"))
        got = _load_tanks(asm, bp.get("stages"), com, t_eff)
        if src is None:
            add_inventory(co, node, com, -got)
        else:
            src.aux_tanks[com] = src.aux_tanks.get(com, 0.0) - got
        loaded[com] = round(got, 3)
    total = sum(loaded.values())
    if total <= 1e-9:
        raise ActionError("tanks already full for the requested propellants")
    parts = ", ".join(f"{t:.2f} t {c}" for c, t in loaded.items())
    return {"summary": f"Refueled {asm.assembly_id}: {parts}", "loaded_tonnes": loaded}


def transfer_propellant(world, co, a):
    src = world.find_assembly(co, a.from_assembly_id)
    require_idle(src)
    dst_co = co
    if getattr(a, "to_company_id", None) and a.to_company_id != co.company_id:
        dst_co = world.companies.get(a.to_company_id)
        if dst_co is None:
            raise ActionError(f"unknown company '{a.to_company_id}'")
        if not (dst_co.allow_all_transfers or co.company_id in dst_co.trusted_peers):
            raise ActionError(f"{dst_co.company_id} has not trusted {co.company_id} for transfers")
    dst = world.find_assembly(dst_co, a.to_assembly_id)
    if dst.node_id != src.node_id:
        raise ActionError("assemblies are not co-located")
    moved = {}
    for f, com in PROP_FIELDS.items():
        t = float(getattr(a, f, None) or 0.0)
        if t <= 0:
            continue
        avail = src.aux_tanks.get(com, 0.0)
        for tank in src.tanks[src.stage_idx:]:
            avail += tank.loaded.get(com, 0.0)
        t = min(t, avail)
        got = _load_tanks(dst, None, com, t)
        left = got
        if src.aux_tanks.get(com, 0.0) > 0:
            take = min(left, src.aux_tanks[com])
            src.aux_tanks[com] -= take
            left -= take
        for tank in reversed(src.tanks[src.stage_idx:]):
            if left <= 1e-9:
                break
            take = min(left, tank.loaded.get(com, 0.0))
            tank.loaded[com] = tank.loaded.get(com, 0.0) - take
            left -= take
        moved[com] = round(got, 3)
    if not moved or sum(moved.values()) <= 0:
        raise ActionError("nothing transferred (empty source or full destination)")
    return {"summary": f"Transferred {moved} from {src.assembly_id} to {dst.assembly_id}"}


async def dock_assemblies(world, co, a):
    p = world.find_assembly(co, a.primary_assembly_id)
    s = world.find_assembly(co, a.secondary_assembly_id)
    require_idle(p)
    require_idle(s)
    if p.node_id != s.node_id:
        raise ActionError("assemblies are not co-located")
    node = world.node(p.node_id) or {}
    if node.get("kind") not in ("earth_surface", "surface", "asteroid_surface"):
        prog_id = s.flight_software.get("orbital_docking") or p.flight_software.get("orbital_docking")
        if not prog_id:
            raise ActionError("orbital docking requires bound orbital_docking flight software")
        prog = co.flight_programs[prog_id]
        from ...physics.flight import run_flight
        bp = co.blueprints.get(s.blueprint_id, {})
        res = await asyncio.to_thread(run_flight, "orbital_docking", bp, program=prog.compiled,
                                      dispersion_seed=world.seed_for(s.assembly_id, "dock"))
        fid = world.new_id("flt")
        res = {**res, "id": fid, "tick": world.tick, "company_id": co.company_id, "company_name": co.name,
               "assembly_id": s.assembly_id, "assembly_label": s.label, "body_id": node.get("body_id", "earth"),
               "from_node": s.node_id, "to_node": p.node_id}
        world.emit(co.company_id, "flight_playback", res)
        if not res.get("success"):
            raise ActionError(f"docking failed: {res.get('diagnostic')}")
    p.docked.append(s.assembly_id)
    s.docked_to = p.assembly_id
    return {"summary": f"Docked {s.assembly_id} to {p.assembly_id} at {p.node_id}"}


def undock_assembly(world, co, a):
    p = world.find_assembly(co, a.assembly_id)
    if not p.docked:
        raise ActionError(f"{p.assembly_id} has no docked children")
    child = p.docked.pop()
    if child in co.assemblies:
        co.assemblies[child].docked_to = None
    return {"summary": f"Undocked {child} from {p.assembly_id}", "created_id": child}


def commission_shipyard_build(world, co, a):
    found = world.find_any_assembly(a.shipyard_assembly_id)
    if found is None:
        raise ActionError(f"unknown shipyard assembly '{a.shipyard_assembly_id}'")
    owner, yard = found
    if not (module_count(world, owner, yard, "shipyard_core") or module_count(world, owner, yard, "frame_shipyard")):
        raise ActionError(f"{yard.assembly_id} has no shipyard")
    tariff = yard.tariff or {}
    if owner.company_id != co.company_id and not tariff.get("public_access"):
        raise ActionError("shipyard is not public")
    fee_per_t = float(tariff.get("shipyard_fee_per_t") or 0.0)
    if fee_per_t > float(a.max_fee_per_t):
        raise ActionError(f"shipyard fee ${fee_per_t:,.0f}/t exceeds max_fee_per_t ${a.max_fee_per_t:,.0f}")
    bp = world.blueprint(co, a.blueprint_id)
    bom = _bom(world, bp)
    node = yard.node_id
    for com, t in bom.items():
        if co.inv(node).get(com, 0.0) + 1e-9 < t:
            raise ActionError(f"BOM short at {node}: need {t:.2f} t {com}")
    fee = fee_per_t * float(bp.get("dry_mass_t", 0.0))
    world.charge(co, fee, "shipyard berth fee")
    for com, t in bom.items():
        take_inventory(co, node, com, t)
    owner.cash += fee
    owner.contract_revenue_usd += fee
    asm = world.make_assembly(co, bp, node, label=getattr(a, "label", None))
    co.assemblies[asm.assembly_id] = asm
    if owner.company_id != co.company_id:
        world.event(owner.company_id, "info", "shipyard_revenue",
                    f"{co.company_id} commissioned {bp['name']} at {yard.assembly_id}: ${fee:,.2f}")
    return {"summary": f"Commissioned {asm.assembly_id} ({bp['name']}) at {yard.assembly_id} for ${fee:,.2f}",
            "created_id": asm.assembly_id}


HANDLERS = {
    "build_assembly": build_assembly,
    "deploy_kit": deploy_kit,
    "repack_assembly": repack_assembly,
    "scrap_assembly": scrap_assembly,
    "repair_assembly": repair_assembly,
    "refuel_assembly": refuel_assembly,
    "transfer_propellant": transfer_propellant,
    "dock_assemblies": dock_assemblies,
    "undock_assembly": undock_assembly,
    "commission_shipyard_build": commission_shipyard_build,
}

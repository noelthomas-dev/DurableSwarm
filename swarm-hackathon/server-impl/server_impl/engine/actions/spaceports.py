"""Earth Spaceports & Store-and-Forward Queue (4 actions).

Documented: pad $650,000 (12 ticks to operational), dish +$250,000 (150 Mbps),
surface transfer $0.08 / tonne-km over 2..10 ticks.
INVENTED: transfer duration = clamp(ceil(km / 2,000), 2, 10) ticks; an assembly's
mass for transfer pricing is its wet mass.
"""

from __future__ import annotations

import math

from ..state import EarthPad, Transit
from ..world import ActionError
from .common import add_inventory, require_idle, take_inventory, wet_mass_t

PAD_COST = 650_000.0
PAD_BUILD_TICKS = 12
DISH_COST = 250_000.0
SURFACE_RATE_PER_T_KM = 0.08


def great_circle_km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)
    return 6371.0 * math.acos(max(-1.0, min(1.0, c)))


def _spaceport(world, co, sid):
    sid = world.resolve_spaceport(co, sid)
    if sid not in world.spaceports:
        raise ActionError(f"unknown spaceport '{sid}'")
    return sid


def build_earth_pad(world, co, a):
    sid = _spaceport(world, co, a.spaceport_id)
    owned = [p for p in co.pads.values() if p.spaceport_id == sid]
    with_dish = bool(getattr(a, "with_ground_dish", False))
    if owned and with_dish and not any(p.has_dish for p in owned):
        world.charge(co, DISH_COST, "ground dish")
        owned[0].has_dish = True
        return {"summary": f"Upgraded pad {owned[0].pad_id} at {sid} with a 150 Mbps ground dish ($250,000)",
                "created_id": owned[0].pad_id}
    cost = PAD_COST + (DISH_COST if with_dish else 0.0)
    world.charge(co, cost, "earth pad")
    pid = world.new_id("pad")
    co.pads[pid] = EarthPad(pad_id=pid, company_id=co.company_id, spaceport_id=sid,
                            operational_tick=world.tick + PAD_BUILD_TICKS, has_dish=with_dish)
    return {"summary": f"Pad {pid} under construction at {sid} (operational at tick {world.tick + PAD_BUILD_TICKS}, ${cost:,.0f})",
            "created_id": pid}


def set_earth_pad_tariff(world, co, a):
    sid = _spaceport(world, co, a.spaceport_id)
    pads = [p for p in co.pads.values() if p.spaceport_id == sid]
    if not pads:
        raise ActionError(f"no owned pad at {sid}")
    for p in pads:
        p.public_access = bool(a.public_access)
        if getattr(a, "launch_fee_usd", None) is not None:
            p.launch_fee_usd = float(a.launch_fee_usd)
        if getattr(a, "dish_peering_fee_usd", None) is not None:
            p.dish_peering_fee_usd = float(a.dish_peering_fee_usd)
    return {"summary": f"Pad tariff at {sid}: public_access={a.public_access}, launch_fee={pads[0].launch_fee_usd}, "
                       f"dish_peering_fee={pads[0].dish_peering_fee_usd}"}


def earth_surface_transfer(world, co, a):
    src = _spaceport(world, co, a.from_spaceport)
    dst = _spaceport(world, co, a.to_spaceport)
    if src == dst:
        raise ActionError("from_spaceport == to_spaceport")
    s1, s2 = world.spaceports[src], world.spaceports[dst]
    km = great_circle_km(s1["lat_deg"], s1["lon_deg"], s2["lat_deg"], s2["lon_deg"])
    ticks = max(2, min(10, math.ceil(km / 2000.0)))
    cargo = {k: float(t) for k, t in (getattr(a, "cargo", None) or {}).items()}
    cargo = {getattr(k, "value", k): t for k, t in cargo.items()}
    mass = sum(cargo.values())
    asm = None
    if getattr(a, "assembly_id", None):
        asm = world.find_assembly(co, a.assembly_id)
        require_idle(asm)
        if asm.node_id != src:
            raise ActionError(f"{asm.assembly_id} is at {asm.node_id}, not {src}")
        mass += wet_mass_t(world, co, asm)
    if mass <= 0:
        raise ActionError("nothing to transfer (cargo and assembly_id both empty)")
    cost = round(mass * km * SURFACE_RATE_PER_T_KM, 2)
    for com, t in cargo.items():
        take_inventory(co, src, com, t)
    try:
        world.charge(co, cost, "surface transfer")
    except ActionError:
        for com, t in cargo.items():
            add_inventory(co, src, com, t)
        raise
    tid = world.new_id("tr")
    world.transits[tid] = Transit(transit_id=tid, company_id=co.company_id, assembly_id=asm.assembly_id if asm else "",
                                  from_node=src, to_node=dst, depart_tick=world.tick, arrival_tick=world.tick + ticks,
                                  tof_hours=ticks * 8.64, transfer_mode="surface", dv_ms=0.0, cargo=cargo,
                                  kind="earth_surface")
    if asm:
        asm.in_transit = True
        asm.status = "in_transit"
        asm.transit_id = tid
    return {"summary": f"Surface transfer {tid}: {mass:.1f} t {src} -> {dst} ({km:,.0f} km, {ticks} ticks, ${cost:,.2f})",
            "created_id": tid}


def cancel_queued_command(world, co, a):
    cmd = co.command_queue.get(a.command_id)
    if cmd is None:
        raise ActionError(f"unknown command '{a.command_id}'")
    if world.tick >= cmd.queued_for_pass_tick:
        raise ActionError(f"{a.command_id} already uplinked at tick {cmd.queued_for_pass_tick}")
    del co.command_queue[a.command_id]
    return {"summary": f"Cancelled {a.command_id} ({cmd.action.kind} -> {cmd.target_node})"}


HANDLERS = {
    "build_earth_pad": build_earth_pad,
    "set_earth_pad_tariff": set_earth_pad_tariff,
    "earth_surface_transfer": earth_surface_transfer,
    "cancel_queued_command": cancel_queued_command,
}

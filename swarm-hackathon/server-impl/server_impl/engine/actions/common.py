"""Helpers shared by action handlers: enum unwrapping, comms links, mass and Δv bookkeeping."""

from __future__ import annotations

import math
from typing import Any

from ...physics.constants import G0_MS2, PROPELLANTS
from ..state import Assembly, Company
from ..world import ActionError, World


def v(x: Any) -> Any:
    """Unwrap Enum values coming from pydantic models."""
    return getattr(x, "value", x)


def dump(model) -> dict:
    return model.model_dump(mode="json", exclude_none=True) if hasattr(model, "model_dump") else dict(model)


def dish_lons(world: World, co: Company) -> list[float]:
    lons = []
    for pad in co.pads.values():
        if pad.has_dish and pad.operational_tick <= world.tick:
            sp = world.spaceports.get(pad.spaceport_id)
            if sp:
                lons.append(float(sp["lon_deg"]))
    return lons


def relay_nodes(world: World, co: Company) -> set[str]:
    out = set()
    for a in co.assemblies.values():
        if a.status == "wreck" or a.in_transit:
            continue
        if module_count(world, co, a, "comms_relay") > 0:
            out.add(a.node_id)
    return out


def link_for_node(world: World, co: Company, node_id: str) -> dict:
    from ...physics.comms import link_for
    node = world.node(node_id) or {"id": node_id, "kind": "earth_orbit"}
    try:
        return link_for(dish_lons(world, co), node, world.tick, relay_nodes(world, co))
    except Exception:
        return {"link_tier": "high_gain_pass", "pass_bandwidth_kbps": 150_000.0, "next_pass_tick": world.tick,
                "light_lag_ticks": 0}


def modules_of(co: Company, a: Assembly) -> list[tuple[str, int]]:
    bp = co.blueprints.get(a.blueprint_id) or {}
    out = []
    for m in bp.get("modules") or []:
        if isinstance(m, str):
            out.append((m, 1))
        else:
            out.append((m.get("kind"), int(m.get("count", 1))))
    return out


def module_count(world: World, co: Company, a: Assembly, kind: str) -> int:
    n = sum(c for k, c in modules_of(co, a) if k == kind)
    for child in a.docked:
        ca = co.assemblies.get(child)
        if ca:
            n += module_count(world, co, ca, kind)
    return n


def stage_specs(co: Company, a: Assembly) -> list[dict]:
    bp = co.blueprints.get(a.blueprint_id) or {}
    return list(bp.get("stages") or [])


def dry_mass_t(co: Company, a: Assembly) -> float:
    bp = co.blueprints.get(a.blueprint_id) or {}
    total = float(bp.get("dry_mass_t") or 0.0)
    for st in stage_specs(co, a)[: a.stage_idx]:
        total -= float(st.get("dry_mass_t") or 0.0)
    if a.stage_idx > 0 and bp.get("fairing"):
        total -= float((bp.get("fairing") or {}).get("mass_t") or 0.0)
    return max(0.1, total)


def wet_mass_t(world: World, co: Company, a: Assembly) -> float:
    m = dry_mass_t(co, a) + a.fuel_t() + sum(a.cargo.values())
    for kid in a.kits:
        k = co.kits.get(kid)
        if k:
            m += k.mass_t
    return m


def _stage_isp(st: dict) -> float:
    try:
        from ...physics.propulsion import isp_vac
        return float(isp_vac(st["propellant"], float(st.get("nozzle_expansion_ratio", 30.0))))
    except Exception:
        return PROPELLANTS[st["propellant"]]["isp_vac_s"]


def available_dv_ms(world: World, co: Company, a: Assembly) -> float:
    specs = stage_specs(co, a)
    m = wet_mass_t(world, co, a)
    dv = 0.0
    for i in range(a.stage_idx, len(a.tanks)):
        tank, st = a.tanks[i], specs[i]
        p = PROPELLANTS[st["propellant"]]
        usable = tank.usable_t(p["lox_frac"], p["fuel"])
        if usable <= 1e-9:
            continue
        isp = _stage_isp(st)
        dv += isp * G0_MS2 * math.log(m / max(1e-6, m - usable))
        m -= usable
    return dv


def burn_dv(world: World, co: Company, a: Assembly, dv_ms: float) -> float:
    """Consume propellant for dv_ms (sequentially through remaining stages). Returns propellant used (t).
    Raises ActionError (without consuming) if the vehicle cannot deliver it."""
    if dv_ms <= 0:
        return 0.0
    have = available_dv_ms(world, co, a)
    if have + 1e-6 < dv_ms:
        raise ActionError(f"insufficient delta-v: need {dv_ms:,.0f} m/s, have {have:,.0f} m/s")
    specs = stage_specs(co, a)
    m = wet_mass_t(world, co, a)
    remaining = dv_ms
    used_total = 0.0
    for i in range(a.stage_idx, len(a.tanks)):
        if remaining <= 1e-9:
            break
        tank, st = a.tanks[i], specs[i]
        p = PROPELLANTS[st["propellant"]]
        usable = tank.usable_t(p["lox_frac"], p["fuel"])
        if usable <= 1e-9:
            continue
        isp = _stage_isp(st)
        need = m * (1.0 - math.exp(-remaining / (isp * G0_MS2)))
        use = min(need, usable)
        consume_stage_propellant(tank, p, use)
        achieved = isp * G0_MS2 * math.log(m / (m - use))
        remaining -= achieved
        m -= use
        used_total += use
    return used_total


def consume_stage_propellant(tank, p: dict, tonnes: float) -> None:
    """Remove `tonnes` of mixed propellant from a stage tank in stoichiometric ratio."""
    lox_frac = p["lox_frac"]
    if lox_frac > 0:
        tank.loaded["lox"] = max(0.0, tank.loaded.get("lox", 0.0) - tonnes * lox_frac)
    tank.loaded[p["fuel"]] = max(0.0, tank.loaded.get(p["fuel"], 0.0) - tonnes * (1.0 - lox_frac))


def set_stage_usable(tank, p: dict, usable_t: float) -> None:
    """After a flight, set the stage's remaining usable propellant (keeps any surplus oxidiser/fuel)."""
    cur = tank.usable_t(p["lox_frac"], p["fuel"])
    if usable_t < cur:
        consume_stage_propellant(tank, p, cur - usable_t)


def add_inventory(co: Company, node_id: str, commodity: str, tonnes: float) -> None:
    inv = co.inv(node_id)
    inv[commodity] = round(inv.get(commodity, 0.0) + tonnes, 6)
    if inv[commodity] <= 1e-9:
        inv.pop(commodity, None)


def take_inventory(co: Company, node_id: str, commodity: str, tonnes: float) -> None:
    inv = co.inv(node_id)
    have = inv.get(commodity, 0.0)
    if have + 1e-9 < tonnes:
        raise ActionError(f"insufficient {commodity} at {node_id}: need {tonnes:.3f} t, have {have:.3f} t")
    add_inventory(co, node_id, commodity, -tonnes)


def require_idle(a: Assembly) -> None:
    if a.in_transit:
        raise ActionError(f"{a.assembly_id} is in transit")
    if a.status == "wreck":
        raise ActionError(f"{a.assembly_id} is a wreck")
    if a.docked_to:
        raise ActionError(f"{a.assembly_id} is docked to {a.docked_to}")

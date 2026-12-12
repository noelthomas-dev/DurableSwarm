"""The per-tick pipeline. One call to `run_tick(world)` = one tick boundary (8.64 sim hours).

Stages (numbering INVENTED except Stage 7 = orderbook clearing, which the docs name):
  1. advance tick, refresh weather for all 50 spaceports, decay AMM flow, reset per-tick launch caps
  2. store-and-forward commands whose execute_tick has arrived
  3. actions queued since the last boundary (per company FIFO) -> action_receipt packets
  4. transit arrivals (incl. landing flights for surface destinations), pad construction completions
  5. off-Earth sites: power, step_site autonomy, recipes/extraction, macro revenue (beamed power, compute)
  6. credit interest
  7. uniform-price batch orderbook clearing per (node_id, commodity) -> order_fill packets
  8. RFP generator + settlement, P2P contracts, consortiums
  9. pass-gated downlinks (recon_geoscan, assay_discovery)
 10. telemetry_pulse per company, 16-tick eviction, metrics
"""

from __future__ import annotations

import asyncio
import logging
import math
import time

from ..data.economy import CREDIT, MACRO_CURVES
from .actions import execute
from .actions.common import add_inventory, link_for_node, module_count, modules_of
from .actions.markets import refund_order
from .rfp_generator import maybe_generate
from .settlement import tick_consortiums, tick_contracts, tick_rfps
from .views import telemetry_pulse
from .world import World

log = logging.getLogger("server_impl.tick")
AMM_DECAY = 0.95  # INVENTED


async def run_tick(world: World) -> None:
    t0 = time.perf_counter()
    world.tick += 1
    for co in world.companies.values():
        co.launches_this_tick = 0
    world.refresh_weather()
    for k in list(world.amm_flow):
        world.amm_flow[k] *= AMM_DECAY

    # 2. store-and-forward
    for co in list(world.companies.values()):
        due = sorted((c for c in co.command_queue.values() if c.execute_tick <= world.tick), key=lambda c: c.execute_tick)
        for cmd in due:
            co.command_queue.pop(cmd.command_id, None)
            await execute(world, co, cmd.action, from_queue=True)

    # 3. queued actions
    for co in list(world.companies.values()):
        batch, co.pending = co.pending, []
        for action in batch:
            await execute(world, co, action)

    # 4. transits + pads
    await process_transits(world)
    for co in world.companies.values():
        for pad in co.pads.values():
            if pad.operational_tick == world.tick and world.tick > 0:
                world.event(co.company_id, "info", "pad_operational", f"Pad {pad.pad_id} at {pad.spaceport_id} is operational")

    # 5. off-Earth sites and macro revenue
    try:
        run_sites(world)
    except Exception:
        log.exception("site stage failed")

    # 6. credit interest
    rate = float(CREDIT.get("interest_per_tick", 0.00015))
    for co in world.companies.values():
        if co.credit_debt > 0:
            co.credit_debt *= 1.0 + rate

    # 7. orderbooks
    clear_orderbooks(world)

    # 8. RFPs / contracts / consortiums
    maybe_generate(world)
    tick_rfps(world)
    tick_contracts(world)
    tick_consortiums(world)

    # 9. downlinks
    flush_downlinks(world)

    # 10. telemetry + eviction
    for co in world.companies.values():
        world.emit(co.company_id, "telemetry_pulse", telemetry_pulse(world, co))
    world.evict()
    world.macro_q_last, world.macro_q = world.macro_q, {}
    world.metrics["tick_durations_ms"].append((time.perf_counter() - t0) * 1000.0)


# --------------------------------------------------------------------- transits
async def process_transits(world: World) -> None:
    from .actions.astrogation import destroy_assembly
    due = [t for t in world.transits.values() if t.arrival_tick <= world.tick]
    for t in due:
        del world.transits[t.transit_id]
        co = world.companies.get(t.company_id)
        if co is None:
            continue
        if t.kind == "pods":
            for com, q in t.cargo.items():
                add_inventory(co, t.to_node, com, q)
            world.event(co.company_id, "info", "pods_caught", f"Mass-driver pods {t.transit_id} caught at {t.to_node}: {t.cargo}")
            continue
        asm = co.assemblies.get(t.assembly_id)
        if t.kind == "earth_surface":
            for com, q in t.cargo.items():
                add_inventory(co, t.to_node, com, q)
            if asm:
                asm.node_id, asm.in_transit, asm.status, asm.transit_id = t.to_node, False, "idle", None
            world.event(co.company_id, "info", "surface_transfer_arrived", f"{t.transit_id} arrived at {t.to_node}")
            continue
        if asm is None:
            continue
        if t.landing:
            ok = await _landing(world, co, asm, t)
            if not ok:
                destroy_assembly(world, co, asm, f"{t.landing['phase']} at {t.to_node} failed")
                continue
        asm.in_transit = False
        asm.status = "idle"
        asm.transit_id = None
        asm.arrived_tick = world.tick
        for child in asm.docked:
            if child in co.assemblies:
                co.assemblies[child].node_id = asm.node_id
                co.assemblies[child].arrived_tick = world.tick
        unloaded = {}
        if t.transfer_mode != "ascent" and asm.cargo:
            for com, q in asm.cargo.items():
                add_inventory(co, asm.node_id, com, q)
            unloaded, asm.cargo = dict(asm.cargo), {}
        world.event(co.company_id, "info", "arrived",
                    f"{asm.assembly_id} arrived at {asm.node_id} ({t.transit_id})" + (f"; unloaded {unloaded}" if unloaded else ""))


async def _landing(world: World, co, asm, t) -> bool:
    from ..physics.flight import run_flight
    phase = t.landing["phase"]
    prog_id = asm.flight_software.get(phase)
    prog = co.flight_programs.get(prog_id) if prog_id else None
    if prog is None:
        return False
    bp = co.blueprints.get(asm.blueprint_id, {})
    node = world.node(t.to_node) or {}
    terrain = {"terrain_slope_deg": node.get("terrain_slope_deg", 6.0), "boulder_hazard": node.get("boulder_hazard", 0.1)}
    try:
        res = await asyncio.to_thread(run_flight, phase, bp, program=prog.compiled, body_id=t.landing["body_id"] or "moon",
                                      terrain=terrain, dispersion_seed=world.seed_for(asm.assembly_id, phase))
    except Exception as e:  # physics failure counts as a failed landing
        res = {"success": False, "outcome": "sim_error", "diagnostic": str(e)}
    fid = world.new_id("flt")
    data = {"id": fid, "tick": world.tick, "company_id": co.company_id, "company_name": co.name,
            "assembly_id": asm.assembly_id, "assembly_label": asm.label, "body_id": t.landing["body_id"],
            "from_node": t.from_node, "to_node": t.to_node, **{k: v for k, v in res.items() if k != "stand_outcome"}}
    link = link_for_node(world, co, t.to_node) if world.is_off_earth(t.to_node) else {"link_tier": "high_gain_pass"}
    if link["link_tier"] == "high_gain_pass":
        world.emit(co.company_id, "flight_playback", data)
    else:
        world.pending_downlinks.append({"company_id": co.company_id, "flush_tick": link.get("next_pass_tick") or world.tick + 1,
                                        "kind": "flight_playback", "data": data, "node_id": t.to_node})
    return bool(res.get("success"))


# --------------------------------------------------------------------- sites
INDUSTRY = ("extractor", "processor", "fabricator", "shipyard_core", "compute_cluster", "solar_power_transmitter",
            "power_beamer", "mass_driver")


def run_sites(world: World) -> None:
    from ..data.recipes import RECIPES_BY_ID
    beamed = {}
    compute = {}
    for co in world.companies.values():
        for a in list(co.assemblies.values()):
            if a.in_transit or a.status == "wreck" or not world.is_off_earth(a.node_id) and not _is_orbit(world, a.node_id):
                continue
            node = world.node(a.node_id) or {}
            sunlit = float(node.get("sunlit_fraction", 0.66))
            mods = dict()
            for k, c in modules_of(co, a):
                mods[k] = mods.get(k, 0) + c
            gen = 0.0
            for k, c in mods.items():
                spec = world.modules.get(k, {})
                g = float(spec.get("power_gen_kw", 0.0)) * c
                gen += g * (sunlit if k == "solar_array" else 1.0)
            policy = a.policy
            duty = float(policy.get("duty_cycle", 1.0)) if policy.get("enabled", True) else 0.0
            cmd = {}
            if a.site_program and a.site_program in co.site_programs:
                cmd = _run_site_program(world, co, a, node, gen) or {}
                if "duty_cycle" in cmd:
                    duty = float(cmd["duty_cycle"])
                if cmd.get("enabled") is False:
                    duty = 0.0
            elif any(m in mods for m in INDUSTRY) and world.is_off_earth(a.node_id):
                duty = 0.0  # step_site is mandatory for off-Earth industry
            draw = sum(float(world.modules.get(k, {}).get("power_draw_kw", 0.0)) * c for k, c in mods.items() if k in INDUSTRY) * duty
            hours = 8.64
            net_kwh = (gen - draw) * hours
            if a.battery_kwh + net_kwh < 0 and draw > 0:
                duty *= max(0.0, (gen * hours + a.battery_kwh) / max(1e-6, draw * hours))
                net_kwh = -a.battery_kwh
            a.battery_kwh = max(0.0, min(a.battery_cap_kwh, a.battery_kwh + net_kwh))
            if duty <= 0:
                continue
            eff = duty * max(0.0, a.health)
            recipe_id = cmd.get("recipe") or policy.get("recipe")
            rec = RECIPES_BY_ID.get(recipe_id) if recipe_id else None
            if rec and mods.get(rec["module"]):
                scale = eff * mods[rec["module"]]
                inv = co.inv(a.node_id)
                deps = node.get("deposits") or {}
                req = rec.get("requires")
                if req and req.startswith("dep_") and deps.get(req[4:], 0.0) <= 0:
                    scale = 0.0
                for com, q in rec["inputs"].items():
                    if q > 0:
                        scale = min(scale, inv.get(com, 0.0) / q)
                if scale > 1e-9:
                    for com, q in rec["inputs"].items():
                        add_inventory(co, a.node_id, com, -q * scale)
                    for com, q in rec["outputs"].items():
                        add_inventory(co, a.node_id, com, q * scale)
                    a.recipe_streak += 1
            if mods.get("solar_power_transmitter") and node.get("kind") == "earth_orbit":
                from ..data.modules import SPT_COUPLING
                coupling = SPT_COUPLING.get(a.node_id, SPT_COUPLING.get("leo", 0.62)) if isinstance(SPT_COUPLING, dict) else 0.62
                spec = world.modules["solar_power_transmitter"]
                mwh = float(spec.get("beam_mwh_per_tick", 6.0)) * mods["solar_power_transmitter"] * coupling * sunlit * eff
                beamed[(co.company_id)] = beamed.get(co.company_id, 0.0) + mwh
            if mods.get("compute_cluster"):
                spec = world.modules["compute_cluster"]
                t = a.bus_temp_k
                jf = 1.0 if 218 <= t <= 335 else (max(0.0, (385 - t) / 50.0) if 335 < t <= 385 else 0.0)
                link = link_for_node(world, co, a.node_id) if world.is_off_earth(a.node_id) else {"link_tier": "high_gain_pass", "pass_bandwidth_kbps": 150000.0}
                cap = (link.get("pass_bandwidth_kbps") or 0.0) / 1200.0 if link["link_tier"] == "high_gain_pass" else 0.0
                pf = min(float(spec.get("pflops", 4.5)) * mods["compute_cluster"] * jf * eff, cap)
                compute[co.company_id] = compute.get(co.company_id, 0.0) + pf
    _pay_macro(world, "beamed_energy", beamed, "beamed_power_revenue_usd")
    _pay_macro(world, "orbital_compute", compute, "orbital_compute_revenue_usd")


def _is_orbit(world, node_id):
    n = world.node(node_id) or {}
    return n.get("kind") == "earth_orbit"


def _pay_macro(world: World, curve: str, qty_by_co: dict, attr: str) -> None:
    from ..physics.economy import macro_price
    total = sum(qty_by_co.values())
    if total <= 0:
        return
    price = macro_price(curve, total, world.tick)
    world.macro_q[curve] = world.macro_q.get(curve, 0.0) + total
    for cid, q in qty_by_co.items():
        co = world.companies[cid]
        rev = q * price
        co.cash += rev
        setattr(co, attr, getattr(co, attr) + rev)


def _run_site_program(world: World, co, a, node: dict, gen_kw: float) -> dict | None:
    """Run the bound step_site program for one tick via physics.site_scenarios (fork-provided)."""
    prog = co.site_programs[a.site_program]
    try:
        from ..physics import site_scenarios
        fn = getattr(site_scenarios, "run_live_site_tick", None)
        if fn is not None:
            return fn(world, co, a, node, prog.compiled, gen_kw)
        from ..vm import VmError
        telem = _basic_site_telem(world, co, a, node, gen_kw)
        if a.latched:
            return a.last_cmd
        out = prog.compiled.run(telem, a.site_mem, op_budget=2400, mem_limit_bytes=16384)
        a.last_cmd = out if isinstance(out, dict) else {}
        return a.last_cmd
    except Exception as e:
        a.latched = True
        world.event(co.company_id, "warning", "vm_error", f"step_site on {a.assembly_id} failed: {e}; actuators latched")
        return a.last_cmd


def _basic_site_telem(world, co, a, node, gen_kw) -> dict:
    from ..data.commodities import COMMODITY_IDS
    inv = co.inv(a.node_id)
    t = {"tick": world.tick, "node_id": a.node_id, "in_transit": a.in_transit, "solar_flux": float(node.get("sunlit_fraction", 0.66)),
         "ticks_to_lighting_change": 1, "env_temp_k": float(node.get("t_sink_k", 250.0)), "ambient_temp_k": float(node.get("t_sink_k", 250.0)),
         "bus_temp_k": a.bus_temp_k, "solar_gen_kw": gen_kw, "nuclear_gen_kw": 0.0, "base_draw_kw": 5.0,
         "battery_kwh": a.battery_kwh, "battery_cap_kwh": a.battery_cap_kwh,
         "battery_pct": a.battery_kwh / max(1e-6, a.battery_cap_kwh), "health": a.health, "sel_latched": a.latched,
         "edac_seu_count": 0, "flare_active": False, "cme_eta_ticks": -1.0, "collision_risk_pct": 0.0,
         "lox_ullage_kpa": 150.0, "lh2_ullage_kpa": 150.0, "lch4_ullage_kpa": 150.0, "solar_dust_coat": 0.0,
         "auger_glaze_mm": 0.0, "repair_parts_needed_t": 0.0, "has_active_fault": a.has_fault, "recipe_streak": a.recipe_streak}
    for c in COMMODITY_IDS:
        t[f"inv_{c}"] = inv.get(c, 0.0)
    for c in ("regolith", "water_ice", "rare_earths", "thorium_isotopes", "pgms"):
        t[f"dep_{c}"] = float((node.get("deposits") or {}).get(c, 0.0)) if co.survey_levels.get(a.node_id) else 0.0
    return t


# --------------------------------------------------------------------- orderbooks
def clear_orderbooks(world: World) -> None:
    from ..physics.economy import clear_uniform_price
    # expire
    for oid, o in list(world.orders.items()):
        if world.tick >= o.expires_tick:
            refund_order(world, o)
            del world.orders[oid]
            world.event(o.company_id, "info", "order_expired", f"Order {oid} expired (ttl); escrow refunded")
    books: dict[tuple[str, str], list] = {}
    for o in world.orders.values():
        books.setdefault((o.node_id, o.commodity), []).append(o)
    for (node, com), orders in books.items():
        bids = [{"id": o.order_id, "company_id": o.company_id, "price": o.limit_price, "quantity": o.remaining, "seq": o.placed_tick}
                for o in orders if o.side == "buy" and o.remaining > 1e-9]
        asks = [{"id": o.order_id, "company_id": o.company_id, "price": o.limit_price, "quantity": o.remaining, "seq": o.placed_tick}
                for o in orders if o.side == "sell" and o.remaining > 1e-9]
        if not bids or not asks:
            continue
        p_star, fills = clear_uniform_price(bids, asks)
        for f in fills:
            b = world.orders[f["buy_order_id"]]
            s = world.orders[f["sell_order_id"]]
            q, px = f["quantity"], f["price"]
            buyer, seller = world.companies[b.company_id], world.companies[s.company_id]
            notional = q * px
            # buyer: pay from escrow (escrowed at limit*(1+fee)), refund price improvement
            used = notional + f["buyer_fee_usd"]
            reserved = q * b.limit_price * 1.005
            b.escrow_cash -= reserved
            buyer.escrow_cash -= reserved
            buyer.cash += reserved - used
            add_inventory(buyer, node, com, q)
            s.escrow_goods -= q
            seller.cash += notional - f["seller_fee_usd"]
            b.remaining -= q
            s.remaining -= q
            tid = world.new_id("trd")
            fill = {"id": tid, "tick": world.tick, "node_id": node, "commodity": com, "buyer_id": b.company_id,
                    "seller_id": s.company_id, "price": round(px, 4), "quantity": round(q, 6)}
            world.recent_trades.append(fill)
            world.emit(b.company_id, "order_fill", fill)
            if s.company_id != b.company_id:
                world.emit(s.company_id, "order_fill", fill)
        for o in orders:
            if o.remaining <= 1e-9 and o.order_id in world.orders:
                if o.side == "buy" and o.escrow_cash > 1e-6:
                    world.companies[o.company_id].cash += o.escrow_cash
                    world.companies[o.company_id].escrow_cash -= o.escrow_cash
                    o.escrow_cash = 0.0
                del world.orders[o.order_id]


# --------------------------------------------------------------------- downlinks
def flush_downlinks(world: World) -> None:
    keep = []
    by_key: dict[tuple, list] = {}
    for d in world.pending_downlinks:
        if d["flush_tick"] > world.tick:
            keep.append(d)
            continue
        co = world.companies.get(d["company_id"])
        if co is None:
            continue
        link = link_for_node(world, co, d.get("node_id") or "leo_return") if d.get("node_id") and world.is_off_earth(d["node_id"]) else {
            "link_tier": "high_gain_pass", "pass_bandwidth_kbps": 150_000.0}
        if link["link_tier"] != "high_gain_pass":
            d["flush_tick"] = link.get("next_pass_tick") or world.tick + 1
            keep.append(d)
            continue
        if d["kind"] == "recon_geoscan":
            by_key.setdefault((d["company_id"], d["body_id"], link.get("pass_bandwidth_kbps")), []).extend(d["cells"])
        elif d["kind"] == "assay_discovery":
            node = world.nodes.get(d["node_id"], {})
            lvl = d["survey_level"]
            deps = node.get("deposits") or {}
            revealed = {k: round(v, 4) for k, v in deps.items()} if lvl >= 2 else {k: round(v, 2) for k, v in list(deps.items())[:2]}
            quirk = (node.get("quirks") or [None])[0] if lvl >= 2 and isinstance(node.get("quirks"), list) else (
                next(iter(node.get("quirks") or {}), None) if lvl >= 2 else None)
            world.emit(d["company_id"], "assay_discovery", {"node_id": d["node_id"], "survey_level": lvl,
                                                            "direct_survey": d.get("direct_survey", False),
                                                            "revealed_deposits": revealed, "discovered_quirk": quirk})
        elif d["kind"] == "flight_playback":
            world.emit(d["company_id"], "flight_playback", d["data"])
    for (cid, body, bw), cells in by_key.items():
        world.emit(cid, "recon_geoscan", {"body_id": body, "pass_bandwidth_kbps": bw, "cells_count": len(cells), "cells": cells})
    world.pending_downlinks = keep

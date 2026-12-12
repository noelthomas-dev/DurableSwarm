"""Astrogation, Mass Drivers, Prospecting & Policy (4 actions).

launch_transit has two regimes (docs_actions §4.5, docs_physics §2–4):

* Earth surface -> Earth orbital shell: explicit `launch_azimuth_deg` inside the spaceport corridor,
  weather hold on `scrub` unless `weather_override`, max 4 RK4 launches per company per tick, and a live
  0.5 s RK4 ascent flown by the bound `ascent` program (plus `booster_landing` if bound). The upper stage
  then pays the plane-change Δv into the target shell inclination from its remaining propellant.
* Orbital / inter-body leg: explicit `tof_hours`; the server prices the patched-conic transfer for the
  caller's (depart_tick, tof_hours) and burns Tsiolkovsky propellant. Surface arrivals (Land Anywhere,
  `site:<body>:<lat>:<lon>`, or an Earth spaceport) fly `powered_descent` / `atmospheric_reentry` on arrival.

INVENTED: lightning RUD chance on weather_override = 0.5 * lightning_risk; mass-driver pod flight time
2 ticks; scan power cost 40 kWh; survey cell noise model.
"""

from __future__ import annotations

import asyncio
import math
import random

from ...physics.constants import SIM_HOURS_PER_TICK
from ..state import Transit
from ..world import ActionError
from .common import (add_inventory, burn_dv, link_for_node, module_count, require_idle, set_stage_usable,
                     take_inventory, v, wet_mass_t)

MAX_LAUNCHES_PER_TICK = 4


def _seed(world, *parts) -> int:
    return world.seed_for(*parts)


def _cargo(a) -> dict[str, float]:
    return {v(k): float(t) for k, t in (getattr(a, "cargo", None) or {}).items()}


def _flight_meta(world, co, asm, fid, from_node, to_node, body_id="earth"):
    return {"id": fid, "tick": world.tick, "company_id": co.company_id, "company_name": co.name,
            "assembly_id": asm.assembly_id, "assembly_label": asm.label, "body_id": body_id,
            "from_node": from_node, "to_node": to_node}


def destroy_assembly(world, co, asm, reason: str) -> None:
    payout = 0.0
    if asm.insured:
        payout = 0.45 * asm.build_cost_usd
        co.cash += payout
    for kid in list(asm.kits):
        co.kits.pop(kid, None)
    co.assemblies.pop(asm.assembly_id, None)
    world.event(co.company_id, "critical", "rud",
                f"{asm.assembly_id} ({asm.label}) lost: {reason}" + (f"; insurance paid ${payout:,.0f}" if payout else ""))


async def _earth_launch(world, co, asm, a):
    from ...physics.flight import run_flight
    from ...physics.launch_geometry import achieved_inclination_deg, check_azimuth, dv_plane

    src = asm.node_id
    sp = world.spaceports[src]
    dest = a.destination_node
    if dest is None:
        raise ActionError("Earth surface launches must target an Earth orbital shell (destination_node)")
    node = world.node(dest)
    if node is None:
        raise ActionError(f"unknown destination_node '{dest}'")
    if node.get("kind") != "earth_orbit":
        raise ActionError(f"Earth surface launches go to an Earth orbital shell first, not '{dest}'")
    az = a.launch_azimuth_deg
    if az is None:
        raise ActionError("launch_azimuth_deg is required for Earth surface launches (no server auto-azimuth)")
    if not check_azimuth(sp, az):
        raise ActionError(f"launch_azimuth_deg {az} outside {src} corridor [{sp['min_azimuth_deg']}, {sp['max_azimuth_deg']}]")
    # pad
    own = [p for p in co.pads.values() if p.spaceport_id == src and p.operational_tick <= world.tick]
    pad_fee, pad_owner = 0.0, None
    if not own:
        public = [(c, p) for c in world.companies.values() for p in c.pads.values()
                  if p.spaceport_id == src and p.public_access and p.operational_tick <= world.tick]
        if not public:
            raise ActionError(f"no operational pad at {src} (own or public)")
        pad_owner, pad = min(public, key=lambda cp: cp[1].launch_fee_usd or 0.0)
        pad_fee = float(pad.launch_fee_usd or 0.0)
        if pad_fee > co.peering_policy.get("max_auto_pad_fee", 0.0) and pad_fee > 0:
            raise ActionError(f"public pad fee ${pad_fee:,.0f} exceeds set_peering_policy max_auto_pad_fee")
    if co.launches_this_tick >= MAX_LAUNCHES_PER_TICK:
        raise ActionError("RK4 surface launch cap reached (4 per company per tick)")
    prog_id = asm.flight_software.get("ascent")
    if not prog_id or prog_id not in co.flight_programs:
        raise ActionError(f"{asm.assembly_id} has no bound ascent flight software")
    booster_prog = None
    if asm.flight_software.get("booster_landing") in co.flight_programs:
        booster_prog = co.flight_programs[asm.flight_software["booster_landing"]].compiled
    wx = world.weather.get(src) or {}
    override = bool(a.weather_override)
    if wx.get("clearance") == "scrub" and not override:
        raise ActionError(f"weather scrub at {src} (wind shear {wx.get('wind_shear_ms', 0):.1f} m/s, lightning "
                          f"{wx.get('lightning_risk', 0):.2f}); holding safely on pad. next_clear_eta_ticks="
                          f"{wx.get('next_clear_eta_ticks')}")
    shear = float(wx.get("wind_shear_ms", 0.0))
    if override and wx.get("clearance") == "scrub":
        shear = max(52.0, 1.65 * shear)
    bp = co.blueprints.get(asm.blueprint_id)
    if not bp or not bp.get("stages"):
        raise ActionError(f"{asm.assembly_id} is not a launch vehicle (no stages)")
    # payload: cargo from node inventory + stowed kits
    cargo = _cargo(a)
    for com, t in cargo.items():
        take_inventory(co, src, com, t)
    kits = []
    for kref in a.kits or []:
        k = co.kits.get(kref) or next((x for x in co.kits.values() if x.label == kref), None)
        if k is None or k.node_id != src:
            for com, t in cargo.items():
                add_inventory(co, src, com, t)
            raise ActionError(f"kit '{kref}' is not stowed at {src}")
        kits.append(k)
    payload = sum(cargo.values()) + sum(k.mass_t for k in kits) + sum(asm.cargo.values())
    cap = float(bp.get("cargo_capacity_t") or 1e9)
    if payload > cap + 1e-6:
        for com, t in cargo.items():
            add_inventory(co, src, com, t)
        raise ActionError(f"payload {payload:.2f} t exceeds cargo_capacity_t {cap:.2f} t")
    if pad_fee:
        world.charge(co, pad_fee, "public pad launch fee")
        pad_owner.cash += pad_fee
        pad_owner.contract_revenue_usd += pad_fee
        world.event(pad_owner.company_id, "info", "pad_fee", f"{co.company_id} launched from your public pad at {src}: ${pad_fee:,.0f}")
    from ...physics.constants import PROPELLANTS
    load = {}
    for i, tank in enumerate(asm.tanks):
        p = PROPELLANTS[tank.propellant]
        load[i] = tank.usable_t(p["lox_frac"], p["fuel"])
    if load.get(0, 0.0) < 1.0:
        for com, t in cargo.items():
            add_inventory(co, src, com, t)
        raise ActionError(f"{asm.assembly_id} Stage 1 tanks are empty (refuel_assembly first); holding on pad")
    co.launches_this_tick += 1
    seed = _seed(world, asm.assembly_id, "ascent")
    t0 = asyncio.get_running_loop().time()
    res = await asyncio.to_thread(
        run_flight, "ascent", bp, program=co.flight_programs[prog_id].compiled, booster_program=booster_prog,
        body_id="earth", spaceport=sp, launch_azimuth_deg=float(az), target_alt_m=float(node["altitude_km"]) * 1000.0,
        target_inc_deg=node.get("inclination_deg"), wind_shear_ms=shear, payload_mass_t=payload,
        propellant_load=load, dispersion_seed=seed)
    world.metrics.setdefault("flight_durations_ms", []).append((asyncio.get_running_loop().time() - t0) * 1000)
    fid = world.new_id("flt")
    res = dict(res)
    if override and wx.get("clearance") == "scrub" and res.get("success"):
        if random.Random(seed).random() < 0.5 * float(wx.get("lightning_risk", 0.0)):
            res["success"] = False
            res["outcome"] = "rud_lightning"
            res["diagnostic"] = "Lightning strike during weather_override launch: vehicle lost"
    playback = {**_flight_meta(world, co, asm, fid, src, dest), **{k: v_ for k, v_ in res.items() if k != "stand_outcome"}}
    if playback.get("outcome") not in ("success",):
        playback["outcome"] = res.get("outcome") or res.get("stand_outcome") or ("success" if res.get("success") else "failure")
    world.emit(co.company_id, "flight_playback", playback)
    world.flights.append({k: playback[k] for k in ("id", "tick", "company_id", "assembly_id", "phase", "outcome", "from_node", "to_node")
                          if k in playback})
    if res.get("booster_recovered"):
        co.recovered_boosters.setdefault(src, []).append(bp["blueprint_id"])
        world.event(co.company_id, "info", "booster_recovered",
                    f"Stage 1 of {asm.assembly_id} recovered at {src} (touchdown {res.get('booster_touchdown_ms', 0):.1f} m/s); "
                    f"next {bp['blueprint_id']} build gets -62% on Stage 1")
    if not res.get("success") and res.get("stand_outcome") == "no_liftoff":
        for com, t in cargo.items():
            add_inventory(co, src, com, t)
        raise ActionError(f"no liftoff, vehicle safed on pad: {res.get('diagnostic', '')} [flight {fid}]")
    if not res.get("success"):
        destroy_assembly(world, co, asm, f"ascent {playback['outcome']}: {res.get('diagnostic', '')}")
        raise ActionError(f"ascent failed ({playback['outcome']}): {res.get('diagnostic', '')} [flight {fid}]")
    # apply separation & remaining propellant
    final_idx = int(res.get("final_stage_idx", len(asm.tanks) - 1))
    remaining = res.get("stage_propellant_remaining_t")
    asm.stage_idx = min(final_idx, len(asm.tanks) - 1)
    for i, tank in enumerate(asm.tanks):
        p = PROPELLANTS[tank.propellant]
        if i < asm.stage_idx:
            tank.loaded = {}
        elif remaining is not None:
            rem = remaining.get(i, remaining.get(str(i), 0.0)) if isinstance(remaining, dict) else remaining[i]
            set_stage_usable(tank, p, float(rem))
    for com, t in cargo.items():
        asm.cargo[com] = asm.cargo.get(com, 0.0) + t
    for k in kits:
        k.node_id = f"assembly:{asm.assembly_id}"
        asm.kits.append(k.kit_id)
    inc_a = res.get("achieved_inclination_deg")
    if inc_a is None:
        inc_a = achieved_inclination_deg(sp["lat_deg"], float(az))
    inc_t = float(node.get("inclination_deg") or inc_a)
    v_orb = math.sqrt(3.986004418e14 / (6_371_000.0 + float(node["altitude_km"]) * 1000.0))
    dv_pc = dv_plane(v_orb, inc_a, inc_t)
    try:
        burn_dv(world, co, asm, dv_pc)
    except ActionError as e:
        destroy_assembly(world, co, asm, f"stranded: plane change {inc_a:.2f}->{inc_t:.2f} deg needs {dv_pc:,.0f} m/s ({e})")
        raise ActionError(f"orbit achieved but plane change into {dest} failed: {e}")
    tid = world.new_id("tr")
    world.transits[tid] = Transit(transit_id=tid, company_id=co.company_id, assembly_id=asm.assembly_id, from_node=src,
                                  to_node=dest, depart_tick=world.tick, arrival_tick=world.tick + 1, tof_hours=0.15,
                                  transfer_mode="ascent", dv_ms=float(res.get("delta_v_expended_ms") or 0.0) + dv_pc)
    asm.in_transit = True
    asm.status = "in_transit"
    asm.transit_id = tid
    asm.node_id = dest
    if not co.reached_orbit:
        co.reached_orbit = True
        world.event(co.company_id, "info", "first_orbit",
                    "First Earth orbit achieved: Venture Credit ceiling raised to $2,500,000")
    return {"summary": (f"Launched {asm.assembly_id} -> {dest} (azimuth {az} deg, transit {tid}); "
                        f"{res.get('diagnostic', '')}; plane change {dv_pc:,.0f} m/s"),
            "created_id": tid, "flight_id": fid}


def _space_transfer(world, co, asm, a):
    from ...physics.lambert import transfer_cost

    if a.tof_hours is None:
        raise ActionError("tof_hours is required for orbital and inter-body transfers (no server auto-Lambert)")
    src = asm.node_id
    landing = None
    if a.destination_node is not None:
        dest = world.resolve_spaceport(co, a.destination_node) if a.destination_node == "earth" else a.destination_node
        dn = world.node(dest)
        if dn is None:
            raise ActionError(f"unknown destination_node '{dest}'")
        if dn.get("kind") in ("surface", "asteroid_surface", "earth_surface"):
            landing = {"body_id": dn.get("body_id"), "lat": dn.get("lat_deg"), "lon": dn.get("lon_deg")}
    else:
        body = a.target_body
        dest = f"site:{body}:{a.target_lat_deg:.2f}:{a.target_lon_deg:.2f}"
        landing = {"body_id": body, "lat": a.target_lat_deg, "lon": a.target_lon_deg}
    if dest == src:
        raise ActionError("already at destination")
    mode = v(a.transfer_mode) or "hohmann"
    try:
        cost = transfer_cost(src, dest, world.tick, float(a.tof_hours), transfer_mode=mode)
    except Exception as e:  # unknown geometry etc.
        raise ActionError(f"transfer evaluation failed: {e}")
    if not cost.get("feasible", True):
        raise ActionError(f"infeasible transfer for tof_hours={a.tof_hours}: {cost.get('reason')}")
    dv = float(cost["total_dv_ms"])
    if landing:
        phase = "atmospheric_reentry" if landing["body_id"] in ("earth", "mars", "venus") else "powered_descent"
        if phase not in asm.flight_software:
            raise ActionError(f"surface arrival at {dest} requires bound {phase} flight software")
        landing["phase"] = phase
    cargo = _cargo(a)
    for com, t in cargo.items():
        take_inventory(co, src, com, t)
    try:
        used = burn_dv(world, co, asm, dv)
    except ActionError:
        for com, t in cargo.items():
            add_inventory(co, src, com, t)
        raise
    for com, t in cargo.items():
        asm.cargo[com] = asm.cargo.get(com, 0.0) + t
    ticks = max(1, math.ceil(float(a.tof_hours) / SIM_HOURS_PER_TICK))
    tid = world.new_id("tr")
    world.transits[tid] = Transit(transit_id=tid, company_id=co.company_id, assembly_id=asm.assembly_id, from_node=src,
                                  to_node=dest, depart_tick=world.tick, arrival_tick=world.tick + ticks,
                                  tof_hours=float(a.tof_hours), transfer_mode=mode, dv_ms=dv, landing=landing)
    asm.in_transit = True
    asm.status = "in_transit"
    asm.transit_id = tid
    asm.node_id = dest
    for child in asm.docked:
        if child in co.assemblies:
            co.assemblies[child].node_id = dest
    return {"summary": (f"Departed {src} -> {dest} ({mode}, tof {a.tof_hours:.1f} h, arrival tick {world.tick + ticks}, "
                        f"dv {dv:,.0f} m/s, {used:.2f} t propellant, transit {tid})"),
            "created_id": tid, "transfer": cost}


async def launch_transit(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    require_idle(asm)
    if world.is_earth_surface(asm.node_id):
        if a.destination_node is None:
            raise ActionError("Land Anywhere targets require an orbital departure; launch to an Earth shell first")
        return await _earth_launch(world, co, asm, a)
    return _space_transfer(world, co, asm, a)


def fire_mass_driver(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    require_idle(asm)
    n = module_count(world, co, asm, "mass_driver")
    if n <= 0:
        raise ActionError(f"{asm.assembly_id} has no mass_driver module")
    node = world.node(asm.node_id) or {}
    body = node.get("body_id")
    from ...physics.constants import BODIES
    bd = BODIES.get(body or "", {})
    if node.get("kind") not in ("surface", "asteroid_surface") or bd.get("rho0", 0.0) > 0:
        raise ActionError("mass drivers fire only from airless body surfaces")
    cargo = _cargo(a)
    mass = sum(cargo.values())
    if mass <= 0 or mass > 25.0 * n + 1e-9:
        raise ActionError(f"cargo must be 0 < m <= {25.0 * n:.0f} t ({n} mass_driver modules x 25 t)")
    dest = world.node(a.destination_node)
    if dest is None or dest.get("body_id") != body or dest.get("kind", "").endswith("surface"):
        raise ActionError("destination_node must be an orbital catch node around the same body")
    v_launch = float(bd.get("v_circ_ms", 1600.0))
    e_kwh = (0.5 * mass * 1000.0 * v_launch ** 2) / (3.6e6 * 0.62)
    if asm.battery_kwh + 1e-6 < e_kwh:
        raise ActionError(f"needs {e_kwh:,.0f} kWh stored energy, battery has {asm.battery_kwh:,.0f} kWh")
    for com, t in cargo.items():
        take_inventory(co, asm.node_id, com, t)
    asm.battery_kwh -= e_kwh
    tid = world.new_id("tr")
    world.transits[tid] = Transit(transit_id=tid, company_id=co.company_id, assembly_id="", from_node=asm.node_id,
                                  to_node=a.destination_node, depart_tick=world.tick, arrival_tick=world.tick + 2,
                                  tof_hours=17.28, transfer_mode="mass_driver", dv_ms=v_launch, cargo=cargo, kind="pods")
    return {"summary": f"Fired {mass:.1f} t pods {asm.node_id} -> {a.destination_node} ({e_kwh:,.0f} kWh, 0.0 t propellant)",
            "created_id": tid}


def _grid_cells(world, body_id: str, clat: float, clon: float, radius: float, seed: int) -> list[dict]:
    rng = random.Random(seed)
    deps = [n for n in world.nodes.values() if n.get("body_id") == body_id and n.get("deposits")]
    cells = []
    for i in range(5):
        for j in range(5):
            lat = max(-89.9, min(89.9, clat + radius * (i - 2) / 2.0))
            lon = ((clon + radius * (j - 2) / 2.0 + 180.0) % 360.0) - 180.0
            grades: dict[str, float] = {}
            for n in deps:
                dlat = (n.get("lat_deg") or 0.0) - lat
                dlon = (n.get("lon_deg") or 0.0) - lon
                w = math.exp(-(dlat * dlat + dlon * dlon) / (2 * 15.0 ** 2))
                for com, g in n["deposits"].items():
                    grades[com] = grades.get(com, 0.0) + g * w
            if body_id in ("moon", "mars", "belt_ceres", "belt_psyche", "belt_vesta", "mercury"):
                grades.setdefault("regolith", 0.85)
            sigma = 0.08
            grades = {k: round(max(0.0, g * (1.0 + rng.gauss(0, sigma))), 4) for k, g in grades.items()}
            cells.append({"body_id": body_id, "lat_deg": round(lat, 3), "lon_deg": round(lon, 3), "scanned_tick": world.tick,
                          "noise_sigma": sigma, "grades": grades, "terrain_slope_deg": round(abs(rng.gauss(8, 6)), 2),
                          "boulder_hazard": round(min(1.0, abs(rng.gauss(0.15, 0.1))), 3),
                          "horizon_sun_mask": round(min(1.0, max(0.0, 0.5 + 0.5 * math.cos(math.radians(lat)) + rng.gauss(0, 0.05))), 3),
                          "co2_atm_available": body_id == "mars"})
    return cells


def scan_surface_swathe(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    require_idle(asm)
    if module_count(world, co, asm, "sensor_suite") <= 0:
        raise ActionError(f"{asm.assembly_id} has no sensor_suite")
    node = world.node(asm.node_id) or {}
    if node.get("body_id") != a.body_id:
        raise ActionError(f"{asm.assembly_id} at {asm.node_id} is not at body {a.body_id}")
    cost_kwh = 40.0
    if asm.battery_kwh < cost_kwh:
        raise ActionError(f"scan needs {cost_kwh} kWh, battery {asm.battery_kwh:.1f} kWh")
    asm.battery_kwh -= cost_kwh
    cells = _grid_cells(world, a.body_id, a.center_lat_deg, a.center_lon_deg, a.radius_deg, _seed(world, asm.assembly_id, "scan"))
    link = link_for_node(world, co, asm.node_id)
    flush_tick = world.tick if link["link_tier"] == "high_gain_pass" else int(link.get("next_pass_tick") or world.tick + 1)
    world.pending_downlinks.append({"company_id": co.company_id, "flush_tick": flush_tick, "kind": "recon_geoscan",
                                    "node_id": asm.node_id, "body_id": a.body_id, "cells": cells})
    # survey level advances for nodes on this body within the swathe
    for n in world.nodes.values():
        if n.get("body_id") != a.body_id or n.get("lat_deg") is None:
            continue
        if abs(n["lat_deg"] - a.center_lat_deg) <= a.radius_deg * 1.5 and abs(((n["lon_deg"] - a.center_lon_deg + 180) % 360) - 180) <= a.radius_deg * 1.5:
            lvl = co.survey_levels.get(n["id"], 0) + 1
            co.survey_levels[n["id"]] = min(3, lvl)
            world.pending_downlinks.append({"company_id": co.company_id, "flush_tick": flush_tick, "kind": "assay_discovery",
                                            "node_id": n["id"], "survey_level": min(3, lvl),
                                            "direct_survey": asm.node_id == n["id"]})
    return {"summary": f"Scanned 5x5 swathe on {a.body_id} at ({a.center_lat_deg}, {a.center_lon_deg}) r={a.radius_deg} deg; "
                       f"downlink at tick {flush_tick} ({link['link_tier']})"}


def set_policy(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    changes = {}
    for f in ("duty_cycle", "recipe", "extract_target", "priority", "enabled", "power_beam_target_node",
              "power_beam_target_company"):
        val = getattr(a, f, None)
        if val is not None:
            asm.policy[f] = v(val)
            changes[f] = v(val)
    if not changes:
        raise ActionError("no policy fields given")
    return {"summary": f"Policy for {asm.assembly_id}: {changes}"}


HANDLERS = {
    "launch_transit": launch_transit,
    "fire_mass_driver": fire_mass_driver,
    "scan_surface_swathe": scan_surface_swathe,
    "set_policy": set_policy,
}

"""JSON views of world state: whoami, telemetry_pulse, snapshots, NEV and leaderboard.

Shapes follow docs_protocol §3 and §5.3 and the sample responses in docs.txt.
Telemetry is pass-gated per assembly (3 tiers): high_gain_pass shows full vitals,
low_rate_beacon shows the beacon summary, occluded_blackout shows status only.
"""

from __future__ import annotations

from ..physics.constants import COMPANY_HISTORY_WINDOW_TICKS
from .actions.common import link_for_node, module_count
from .state import Assembly, Company
from .world import World


def home_spaceport_view(world: World, co: Company) -> dict:
    sp = world.spaceports[co.home_spaceport_id]
    wx = world.weather.get(co.home_spaceport_id, {})
    return {"id": sp["id"], "name": sp.get("name"), "lat_deg": sp["lat_deg"], "lon_deg": sp["lon_deg"],
            "elevation_m": sp.get("elevation_m"), "min_azimuth_deg": sp["min_azimuth_deg"],
            "max_azimuth_deg": sp["max_azimuth_deg"], "weather": wx.get("clearance", "clear"), "live_weather": wx}


def appraise(world: World, co: Company) -> dict:
    off_earth = 0.0
    fleet = 0.0
    for a in co.assemblies.values():
        base = a.build_cost_usd
        if a.status == "wreck" or a.health <= 0.05:
            val = 0.05 * base
        elif world.is_off_earth(a.node_id):
            val = 1.10 * base
        else:
            val = base * max(0.0, a.health)
        if world.is_off_earth(a.node_id):
            off_earth += val
        else:
            fleet += val
    kits = sum(k.build_cost_usd for k in co.kits.values())
    boosters = 0.0
    for sid, bps in co.recovered_boosters.items():
        for bp_id in bps:
            bp = co.blueprints.get(bp_id, {})
            boosters += 0.62 * float(bp.get("stage1_cost_share", 0.0)) * float(bp.get("build_cost_usd", 0.0))
    pads = max(0, len(co.pads) - 1) * 650_000.0
    stock = 0.0
    for node, inv in co.inventories.items():
        for com, t in inv.items():
            c = world.commodities.get(com, {})
            px = float(c.get("export_price_usd_per_t") or c.get("earth_mid_price_usd_per_t") or 0.0)
            stock += 0.5 * px * t
    for o in world.orders.values():
        if o.company_id == co.company_id and o.side == "sell":
            px = float(world.commodities.get(o.commodity, {}).get("earth_mid_price_usd_per_t", 0.0))
            stock += 0.5 * px * o.escrow_goods
    return {"off_earth": off_earth, "fleet": fleet + kits + boosters + pads, "stock": stock}


def nev(world: World, co: Company) -> float:
    ap = appraise(world, co)
    return round(co.cash + co.escrow_cash + ap["off_earth"] + ap["fleet"] + ap["stock"] - co.credit_debt, 2)


def whoami(world: World, co: Company) -> dict:
    ap = appraise(world, co)
    return {
        "company_id": co.company_id, "name": co.name, "tick": world.tick, "cash_usd": round(co.cash, 2),
        "credit_debt": round(co.credit_debt, 2), "credit_limit_usd": world.credit_limit(co),
        "net_economic_value": nev(world, co), "physical_off_earth_assets_value": round(ap["off_earth"], 2),
        "beamed_power_revenue_usd": round(co.beamed_power_revenue_usd, 2),
        "orbital_compute_revenue_usd": round(co.orbital_compute_revenue_usd, 2),
        "connected": world.companies[co.company_id].ws_sockets > 0,
        "retention_window_ticks": COMPANY_HISTORY_WINDOW_TICKS, "home_spaceport_id": co.home_spaceport_id,
        "home_spaceport": home_spaceport_view(world, co), "stream_epoch": world.streams[co.company_id].epoch,
        "stream_latest_seq": world.streams[co.company_id].latest_seq, "reached_orbit": co.reached_orbit,
    }


def assembly_vitals(world: World, co: Company, a: Assembly) -> dict:
    link = link_for_node(world, co, a.node_id) if world.is_off_earth(a.node_id) else {
        "link_tier": "high_gain_pass", "next_pass_tick": world.tick}
    tier = link["link_tier"]
    base = {"assembly_id": a.assembly_id, "label": a.label, "blueprint_id": a.blueprint_id, "node_id": a.node_id,
            "in_transit": a.in_transit, "link_tier": tier}
    if tier == "high_gain_pass":
        base.update({"health": round(a.health, 4), "battery_kwh": round(a.battery_kwh, 2), "fuel_t": round(a.fuel_t(), 3),
                     "power_ratio": 1.0 if a.battery_kwh > 0 else 0.0, "bus_temp_k": round(a.bus_temp_k, 2),
                     "has_fault": a.has_fault, "status": a.status, "stage_idx": a.stage_idx})
    elif tier == "low_rate_beacon":
        base.update({"alive": a.status != "wreck", "health_bucket": "nominal" if a.health > 0.7 else ("degraded" if a.health > 0.3 else "critical"),
                     "power_ok": a.battery_kwh > 0.1 * max(1.0, a.battery_cap_kwh), "fault_flag": a.has_fault,
                     "next_pass_tick": link.get("next_pass_tick")})
    else:
        base.update({"status": "blackout", "next_pass_tick": link.get("next_pass_tick")})
    return base


def telemetry_pulse(world: World, co: Company) -> dict:
    wx = world.weather.get(co.home_spaceport_id, {})
    return {
        "tick": world.tick, "cash": round(co.cash, 2), "credit_debt": round(co.credit_debt, 2),
        "beamed_power_revenue_usd": round(co.beamed_power_revenue_usd, 2),
        "orbital_compute_revenue_usd": round(co.orbital_compute_revenue_usd, 2),
        "home_spaceport_id": co.home_spaceport_id, "home_weather": wx,
        "in_transit_count": sum(1 for a in co.assemblies.values() if a.in_transit),
        "command_queue_len": len(co.command_queue),
        "assemblies": [assembly_vitals(world, co, a) for a in co.assemblies.values()],
    }


def _assembly_full(world: World, co: Company, a: Assembly) -> dict:
    v = assembly_vitals(world, co, a)
    v["id"] = a.assembly_id
    if v["link_tier"] == "high_gain_pass":
        v.update({"tanks": [{"stage_idx": i, "propellant": t.propellant, "capacity_t": t.capacity_t,
                             "loaded": {k: round(x, 3) for k, x in t.loaded.items()}} for i, t in enumerate(a.tanks)],
                  "aux_tanks": a.aux_tanks, "cargo": a.cargo, "kits": a.kits, "flight_software": a.flight_software,
                  "site_program": a.site_program, "policy": a.policy, "docked": a.docked, "docked_to": a.docked_to,
                  "tariff": a.tariff, "insured": a.insured, "transit_id": a.transit_id})
    return v


def snapshot(world: World, co: Company, compact: bool) -> dict:
    """Cold-recovery snapshot. Never includes ephemeral stream history (docs_protocol §3.2)."""
    out = {
        "tick": world.tick, "company_id": co.company_id, "compact": compact, "cash_usd": round(co.cash, 2),
        "credit_debt": round(co.credit_debt, 2), "net_economic_value": nev(world, co),
        "home_spaceport_id": co.home_spaceport_id,
        "assemblies": [(assembly_vitals(world, co, a) | {"id": a.assembly_id}) if compact else _assembly_full(world, co, a)
                       for a in co.assemblies.values()],
        "transits": [{"transit_id": t.transit_id, "assembly_id": t.assembly_id, "from_node": t.from_node, "to_node": t.to_node,
                      "depart_tick": t.depart_tick, "arrival_tick": t.arrival_tick, "transfer_mode": t.transfer_mode,
                      "dv_ms": round(t.dv_ms, 1)} for t in world.transits.values() if t.company_id == co.company_id],
        "command_queue": [{"command_id": c.command_id, "kind": c.action.kind, "target_node": c.target_node,
                           "queued_tick": c.queued_tick, "queued_for_pass_tick": c.queued_for_pass_tick,
                           "execute_tick": c.execute_tick} for c in co.command_queue.values()],
        # explicitly empty ephemeral collections (ingest these from the stream)
        "geo_scans": [], "recent_flights": [], "recent_action_results": [], "private_events": [], "dm_inbox": [],
    }
    if compact:
        return out
    out.update({
        "escrow_cash": round(co.escrow_cash, 2),
        "inventories": {n: {k: round(x, 4) for k, x in inv.items()} for n, inv in co.inventories.items() if inv},
        "blueprints": list(co.blueprints.values()),
        "kits": [k.__dict__ for k in co.kits.values()],
        "earth_pads": [p.__dict__ for p in co.pads.values()],
        "pads": [p.__dict__ for p in co.pads.values()],
        "flight_programs": [{"program_id": p.program_id, "name": p.name, "phase": p.phase, "uploaded_tick": p.uploaded_tick,
                             "source_bytes": len(p.source.encode())} for p in co.flight_programs.values()],
        "site_programs": [{"program_id": p.program_id, "name": p.name, "uploaded_tick": p.uploaded_tick,
                           "source_bytes": len(p.source.encode())} for p in co.site_programs.values()],
        "orders": [o.__dict__ for o in world.orders.values() if o.company_id == co.company_id],
        "contracts": [c for c in world.contracts.values() if co.company_id in (c["proposer_id"], c["counterparty_id"])],
        "recovered_boosters": co.recovered_boosters,
        "node_links": {n: link_for_node(world, co, n) for n in {a.node_id for a in co.assemblies.values()} if world.is_off_earth(n)},
        "survey_levels": co.survey_levels, "trusted_peers": sorted(co.trusted_peers),
        "peering_policy": co.peering_policy, "power_subscriptions": co.power_subscriptions,
    })
    return out


def leaderboard(world: World, caller: Company | None) -> dict:
    rows = []
    for co in world.companies.values():
        rows.append((nev(world, co), co))
    rows.sort(key=lambda x: -x[0])
    board, rankings = [], []
    for i, (val, co) in enumerate(rows, start=1):
        score = {"net_economic_value": val, "reached_orbit": co.reached_orbit,
                 "assemblies": len(co.assemblies), "off_earth_assets": sum(1 for a in co.assemblies.values() if world.is_off_earth(a.node_id))}
        mine = caller is not None and caller.company_id == co.company_id
        if mine:
            score.update({"cash_usd": round(co.cash, 2), "credit_debt": round(co.credit_debt, 2),
                          "beamed_power_revenue_usd": co.beamed_power_revenue_usd,
                          "orbital_compute_revenue_usd": co.orbital_compute_revenue_usd,
                          "export_revenue_usd": co.export_revenue_usd, "contract_revenue_usd": co.contract_revenue_usd})
        else:
            score.update({"cash_usd": None, "credit_debt": None})
        row = {"rank": i, "company_id": co.company_id, "name": co.name, "is_bot": co.is_bot, "me": mine, "score": score}
        board.append(row)
        rankings.append({"rank": i, "company_id": co.company_id, "name": co.name, "net_economic_value": val})
    return {"tick": world.tick, "leaderboard": board, "rankings": rankings}

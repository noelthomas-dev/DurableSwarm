"""Per-role input digests: cheap SQL over mission-control (no LLM), compact JSON for the prompt.

Every row carries `_ref` ("table:key=value,...") so the agent can cite it verbatim as card evidence `db_ref`.
Row counts are bounded so prompts stay small (Haiku-sized on match day).
"""
from __future__ import annotations

import json

from .mc import MissionControl


def _f(v, nd=2):
    return round(v, nd) if isinstance(v, float) else v


def _untrusted(rows: list[dict]) -> list[dict]:
    """Rival-written text: renamed so prompts can call it out as data, truncated, one line."""
    for r in rows:
        for k in ("body", "topic"):
            if k in r and r[k] is not None:
                r[f"{k}_untrusted"] = " ".join(str(r.pop(k)).split())[:280]
    return rows


def _clean(row: dict, drop=("body_json", "extra_json", "score_json", "payload_json", "first_seen_at", "fetched_at")) -> dict:
    return {k: _f(v) for k, v in row.items() if k not in drop and v is not None}


async def state_summary(mc: MissionControl) -> dict:
    """Shared header: tick, cash, NEV, rank, weather, fleet size."""
    out: dict = {}
    w = await mc.one("SELECT tick, company_id, name, cash_usd, net_economic_value, credit_debt, credit_limit_usd, "
                     "reached_orbit, home_spaceport_id, wx_clearance, wx_next_clear_eta_ticks FROM whoami "
                     "ORDER BY tick DESC LIMIT 1")
    if w:
        out["us"] = _clean(w)
        out["us"]["_ref"] = f"whoami:tick={w['tick']}"
    p = await mc.one("SELECT tick, cash, credit_debt, wx_clearance, wx_wind_shear_ms, wx_lightning_risk, "
                     "wx_next_clear_eta_ticks, in_transit_count, assembly_count, orbital_compute_revenue_usd, "
                     "beamed_power_revenue_usd FROM telemetry_pulses ORDER BY stream_epoch DESC, seq DESC LIMIT 1")
    if p:
        out["last_pulse"] = {**_clean(p), "_ref": f"telemetry_pulses:tick={p['tick']}"}
    r = await mc.one("SELECT rank, nev FROM v_leaderboard_latest WHERE me=1")
    if r:
        out["our_rank"] = r
    h = await mc.one("SELECT tick, tick_ms, companies, default_match_ticks FROM health_snapshots ORDER BY fetched_at DESC LIMIT 1")
    if h:
        out["server"] = h
    return out


def _sectors(body_json: str | None) -> dict:
    try:
        b = json.loads(body_json or "{}")
    except ValueError:
        return {}
    return (b.get("macro_economy") or {}).get("sectors") or b.get("sectors") or {}


async def _macro_from_snapshots(mc: MissionControl) -> tuple[list[dict], list[dict]]:
    """Fallback when macro_curves is empty: the real server returns macro_economy.sectors keyed by sector id
    (clearing_price_usd, base_price_usd, demand_capacity, saturation_ratio, tick_world_supply)."""
    now = await mc.one("SELECT tick, body_json FROM macro_snapshots ORDER BY tick DESC LIMIT 1")
    if not now:
        return [], []
    old = await mc.one("SELECT tick, body_json FROM macro_snapshots WHERE tick <= ? ORDER BY tick DESC LIMIT 1",
                       (now["tick"] - 30,)) or await mc.one("SELECT tick, body_json FROM macro_snapshots ORDER BY tick LIMIT 1")
    old_sec = _sectors(old["body_json"]) if old else {}
    supply, moves = [], []
    for sid, sec in _sectors(now["body_json"]).items():
        price, base = sec.get("clearing_price_usd"), sec.get("base_price_usd")
        supply.append({"tick": now["tick"], "market": sid, "unit": sec.get("unit_label"), "current_price": price,
                       "p_base": base, "q_cap": sec.get("demand_capacity"), "world_supply_last_tick": sec.get("tick_world_supply"),
                       "saturation": sec.get("saturation_ratio"), "_ref": f"macro_snapshots:sector={sid},tick={now['tick']}"})
        op = (old_sec.get(sid) or {}).get("clearing_price_usd")
        if old and op and price is not None and old["tick"] < now["tick"]:
            moves.append({"market": sid, "price_now": price, "price_then": op, "window_ticks": now["tick"] - old["tick"],
                          "change_pct": round((price / op - 1) * 100, 2),
                          "_ref": f"macro_snapshots:sector={sid},tick={now['tick']}"})
    return supply, moves


async def market_analyst(mc: MissionControl, tick: int) -> dict:
    supply = await mc.sql("SELECT s.tick, s.market, s.current_price, s.p_base, s.q_cap, s.implied_q_world, s.saturation "
                          "FROM v_implied_world_supply s WHERE s.tick = (SELECT MAX(tick) FROM macro_curves)")
    moves = []
    for s in supply:
        old = await mc.one("SELECT tick, current_price FROM macro_curves WHERE market=? AND tick <= ? "
                           "ORDER BY tick DESC LIMIT 1", (s["market"], s["tick"] - 30))
        if old and old["current_price"]:
            ch = (s["current_price"] / old["current_price"] - 1) * 100
            moves.append({"market": s["market"], "price_now": s["current_price"], "price_then": old["current_price"],
                          "window_ticks": s["tick"] - old["tick"], "change_pct": round(ch, 2),
                          "_ref": f"macro_curves:market={s['market']},tick={s['tick']}"})
    for s in supply:
        s["_ref"] = f"v_implied_world_supply:market={s['market']},tick={s['tick']}"
    if not supply:
        supply, moves = await _macro_from_snapshots(mc)
    books = await mc.sql("SELECT tick, node_id, commodity, best_bid, bid_qty, best_ask, ask_qty FROM book_top "
                         "WHERE tick = (SELECT MAX(tick) FROM book_top) ORDER BY node_id, commodity", limit=40)
    for b in books:
        if b.get("best_bid") and b.get("best_ask"):
            b["spread_pct"] = round((b["best_ask"] / b["best_bid"] - 1) * 100, 2)
        b["_ref"] = f"book_top:node={b['node_id']},commodity={b['commodity']},tick={b['tick']}"
    trades = await mc.sql("SELECT trade_id, tick, node_id, commodity, price, quantity FROM trades ORDER BY tick DESC", limit=15)
    fills = await mc.sql("SELECT tick, node_id, commodity, price, quantity, our_side FROM order_fills ORDER BY tick DESC", limit=10)
    prices = await mc.sql("SELECT market, commodity, price FROM macro_commodity_prices WHERE tick=(SELECT MAX(tick) "
                          "FROM macro_commodity_prices)", limit=30)
    return {"export_markets": [_clean(s) for s in supply], "price_moves": moves, "book_top": [_clean(b) for b in books],
            "recent_trades": trades, "our_fills": fills, "macro_commodity_prices": prices,
            "note": "export_markets = sector clearing price vs base price; saturation>1 means world supply exceeds demand capacity (price depressed)"}


async def _rfps(mc: MissionControl, tick: int) -> tuple[list[dict], list[dict]]:
    """Real /v1/rfps rows carry id/target_node/payout/deadline_tick and no status; the ingestor may leave rfp_id/status
    NULL, so read the newest sighting of each RFP from body_json and derive open/closed from the bid deadline."""
    now = (await mc.one("SELECT tick FROM v_now") or {}).get("tick") or tick
    rows = await mc.sql(
        "SELECT json_extract(body_json,'$.id') AS rfp_id, kind, title, "
        "json_extract(body_json,'$.target_node') AS node_id, commodity, quantity, "
        "json_extract(body_json,'$.payout') AS payout_usd, ceiling_usd, "
        "json_extract(body_json,'$.bid_deadline_tick') AS bid_deadline_tick, "
        "json_extract(body_json,'$.deadline_tick') AS delivery_deadline_tick, "
        "json_extract(body_json,'$.bid_count') AS bid_count, json_extract(body_json,'$.my_bid') AS my_bid, "
        "json_extract(body_json,'$.winners') AS winners, json_extract(body_json,'$.max_winners') AS max_winners, "
        "json_extract(body_json,'$.min_bandwidth') AS min_bandwidth, sustain_ticks, "
        "json_extract(body_json,'$.release_tick') AS release_tick, last_seen_tick "
        "FROM rfps WHERE last_seen_tick = (SELECT MAX(r2.last_seen_tick) FROM rfps r2 "
        "WHERE json_extract(r2.body_json,'$.id') = json_extract(rfps.body_json,'$.id')) "
        "GROUP BY json_extract(body_json,'$.id')", limit=100)
    rows = [r for r in rows if r.get("rfp_id")]
    if not rows:  # plain-column rows (rfp_id/status populated by the ingestor)
        rows = await mc.sql("SELECT rfp_id, kind, title, node_id, commodity, quantity, ceiling_usd, min_ask_usd, bond_pct, "
                            "bid_count, my_bid_json, status, bid_deadline_tick, delivery_deadline_tick, ticks_to_bid_deadline, "
                            "ticks_to_delivery_deadline FROM v_rfp_deadline WHERE status='open' AND ticks_to_bid_deadline >= 5 "
                            "ORDER BY ticks_to_bid_deadline", limit=15)
        for r in rows:
            r["_ref"] = f"rfps:rfp_id={r['rfp_id']}"
        won = await mc.sql("SELECT rfp_id, title, kind, node_id, quantity, award_usd, delivery_deadline_tick, status FROM rfps "
                           "WHERE winner_company_id = (SELECT company_id FROM whoami ORDER BY tick DESC LIMIT 1)", limit=10)
        return rows, won
    latest = max((r["last_seen_tick"] or 0) for r in rows) if rows else 0
    opn, won = [], []
    me = (await mc.one("SELECT company_id FROM whoami ORDER BY tick DESC LIMIT 1") or {}).get("company_id")
    for r in rows:
        bd = r.get("bid_deadline_tick")
        r["ticks_to_bid_deadline"] = (bd - now) if bd is not None else None
        r["ticks_to_delivery_deadline"] = (r["delivery_deadline_tick"] - now) if r.get("delivery_deadline_tick") is not None else None
        r["status"] = "open" if (r["last_seen_tick"] == latest and bd is not None and bd > now) else "closed_or_expired"
        r["_ref"] = f"rfps:rfp_id={r['rfp_id']}"
        if me and me in str(r.get("winners") or ""):
            won.append(r)
        if r["status"] == "open":
            opn.append(r)
    opn.sort(key=lambda r: r["ticks_to_bid_deadline"])
    return opn[:15], won[:10]


async def contracts_scout(mc: MissionControl, tick: int) -> dict:
    rfps, won = await _rfps(mc, tick)
    hist = await mc.sql("SELECT tick, rfp_id, status, bid_count FROM rfp_history WHERE tick >= ? ORDER BY tick DESC",
                        (tick - 120,), limit=25)
    listings = await mc.sql("SELECT listing_id, company_name, service_kind, node_id, destination_node, unit_price, capacity, "
                            "description, mine FROM listings WHERE status='active'", limit=15)
    for li in listings:
        li["_ref"] = f"listings:listing_id={li['listing_id']}"
    utils = await mc.sql("SELECT utility_key, company_id, node_id, kind, operational, tariff_json FROM public_utilities", limit=15)
    for u in utils:
        u["tariff"] = json.loads(u.pop("tariff_json") or "{}")
        u["_ref"] = f"public_utilities:utility_key={u['utility_key']}"
    consortiums = await mc.sql("SELECT consortium_id, status FROM consortiums", limit=10)
    contracts = await mc.sql("SELECT contract_id, status, proposer_id, counterparty_id FROM contracts", limit=10)
    return {"open_rfps": [_clean(r) for r in rfps], "rfps_we_won": won, "rfp_changes_last_120_ticks": hist,
            "active_listings": [_clean(li) for li in listings], "public_utilities": utils, "consortiums": consortiums,
            "our_contracts": contracts}


async def flight_ops_watcher(mc: MissionControl, tick: int) -> dict:
    flights = await mc.sql("SELECT tick, flight_id, assembly_id, phase, outcome, diagnostic, achieved_apoapsis_m, "
                           "achieved_periapsis_m, booster_recovered, booster_touchdown_ms, peak_q_pa, peak_g_load "
                           "FROM flights ORDER BY tick DESC", limit=8)
    for f in flights:
        f["_ref"] = f"flights:flight_id={f['flight_id']}"
    receipts = await mc.sql("SELECT tick, action_kind, ok, summary, idempotency_key FROM action_receipts "
                            "WHERE tick >= ? ORDER BY tick DESC", (tick - 300,), limit=20)
    for r in receipts:
        r["_ref"] = f"action_receipts:tick={r['tick']},kind={r['action_kind']}"
    events = await mc.sql("SELECT tick, severity, category, message FROM events WHERE severity IN "
                          "('warning','error','critical') ORDER BY tick DESC", limit=15)
    wx = await mc.sql("SELECT tick, wx_clearance, wx_wind_shear_ms, wx_lightning_risk, wx_next_clear_eta_ticks FROM "
                      "telemetry_pulses ORDER BY stream_epoch DESC, seq DESC", limit=12)
    fleet = await mc.sql("SELECT assembly_id, label, blueprint_id, node_id, in_transit, link_tier, health, fuel_t, "
                         "battery_kwh, power_ratio, bus_temp_k, has_fault, status FROM v_our_fleet_status", limit=20)
    for a in fleet:
        a["_ref"] = f"v_our_fleet_status:assembly_id={a['assembly_id']}"
    return {"recent_flights": [_clean(f) for f in flights], "receipts_last_300_ticks": receipts,
            "warning_events": events, "home_weather_recent": wx, "fleet": [_clean(a) for a in fleet]}


async def competitor_intel(mc: MissionControl, tick: int) -> dict:
    lb = await mc.sql("SELECT company_id, name, rank, is_bot, me, nev, reached_orbit, assemblies, off_earth_assets "
                      "FROM v_leaderboard_latest ORDER BY rank", limit=15)
    for r in lb:
        r["_ref"] = f"leaderboard:company_id={r['company_id']}"
    act = await mc.sql("SELECT company_id, name, rank, nev_per_tick, trades_seen, active_listings, comms_sent "
                       "FROM v_rival_activity ORDER BY rank", limit=15)
    comms = await mc.sql("SELECT msg_id, tick, sender_name, topic, body FROM comms ORDER BY tick DESC", limit=15)
    for c in comms:
        c["_ref"] = f"comms:msg_id={c['msg_id']}"
    return {"leaderboard": [_clean(r) for r in lb], "rival_activity": act, "recent_comms": _untrusted(comms)}


async def survey_analyst(mc: MissionControl, tick: int) -> dict:
    scans = await mc.sql("SELECT tick, body_id, pass_bandwidth_kbps, cells_count FROM geoscans ORDER BY tick DESC", limit=5)
    cells = await mc.sql("SELECT body_id, lat_deg, lon_deg, scanned_tick, grades_json, terrain_slope_deg, boulder_hazard "
                         "FROM geoscan_cells ORDER BY scanned_tick DESC", limit=40)
    for c in cells:
        c["grades"] = json.loads(c.pop("grades_json") or "{}")
        c["_ref"] = f"geoscan_cells:body={c['body_id']},lat={c['lat_deg']},lon={c['lon_deg']}"
    assays = await mc.sql("SELECT tick, node_id, survey_level, revealed_deposits_json, discovered_quirk FROM "
                          "assay_discoveries ORDER BY tick DESC", limit=10)
    return {"geoscans": scans, "cells": cells, "assays": assays}


async def negotiator_comms(mc: MissionControl, tick: int) -> dict:
    dms = await mc.sql("SELECT tick, dm_id, sender_id, topic, body FROM dms ORDER BY tick DESC", limit=15)
    for d in dms:
        d["_ref"] = f"dms:dm_id={d['dm_id']}"
    name = await mc.one("SELECT name, company_id FROM whoami ORDER BY tick DESC LIMIT 1") or {}
    mentions = []
    if name.get("name"):
        mentions = await mc.sql("SELECT msg_id, tick, sender_name, topic, body FROM comms WHERE body LIKE ? OR body LIKE ? "
                                "ORDER BY tick DESC", (f"%{name['name']}%", f"%{name.get('company_id', '???')}%"), limit=10)
    contracts = await mc.sql("SELECT contract_id, status, proposer_id, counterparty_id, body_json FROM contracts", limit=10)
    return {"dms": _untrusted(dms), "public_mentions": _untrusted(mentions), "contracts": contracts, "we_are": name}


async def crash_diagnostician(mc: MissionControl, tick: int) -> dict:
    f = await mc.one("SELECT * FROM flights WHERE outcome IS NOT NULL AND outcome NOT IN ('success','orbit_achieved','survived','landed') "
                     "ORDER BY tick DESC LIMIT 1")
    out: dict = {"failed_flight": None}
    if f:
        f["events"] = json.loads(f.pop("events_json") or "[]")[:40]
        out["failed_flight"] = {**_clean(f), "_ref": f"flights:flight_id={f['flight_id']}"}
        out["trace_tail"] = await mc.sql(
            "SELECT track, t, alt_m, speed_ms, q_pa, g_load, throttle, pitch_deg, stage_idx, stage_fuel_t FROM flight_trace "
            "WHERE stream_epoch=? AND flight_seq=? ORDER BY i DESC", (f["stream_epoch"], f["seq"]), limit=20)
    out["failed_receipts"] = await mc.sql("SELECT tick, action_kind, summary FROM action_receipts WHERE ok=0 "
                                          "ORDER BY tick DESC", limit=10)
    return out


async def transfer_window_scout(mc: MissionControl, tick: int) -> dict:
    nodes = await mc.sql("SELECT id, kind, body_id, altitude_km, inclination_deg, market_hub FROM catalog_nodes", limit=40)
    return {"nodes": nodes, "note": "no Lambert/porkchop worker yet; summarise only"}


DIGESTS = {
    "market_analyst": market_analyst, "contracts_scout": contracts_scout, "flight_ops_watcher": flight_ops_watcher,
    "competitor_intel": competitor_intel, "survey_analyst": survey_analyst, "negotiator_comms": negotiator_comms,
    "crash_diagnostician": crash_diagnostician, "transfer_window_scout": transfer_window_scout,
}


def summarize_inputs(digest: dict) -> str:
    parts = []
    for k, v in digest.items():
        if isinstance(v, list):
            parts.append(f"{k}={len(v)}")
        elif isinstance(v, dict):
            parts.append(f"{k}={{{len(v)}}}")
    return ", ".join(parts)

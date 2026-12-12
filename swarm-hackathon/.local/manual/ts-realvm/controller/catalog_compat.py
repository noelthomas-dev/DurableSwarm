"""Normalize the REAL match server's /v1/catalog into the shape the controller and triage were built on (the practice
server's). Idempotent: an already-normalized (or practice) catalog passes through unchanged.

Real server (cislunar_nea, 2026-12-12):
  spot_prices_by_hub = {hub: {commodity: <float price>}}      -> {hub: {commodity: {"mid", "ask"}}}
  spot_prices_earth  = {commodity: <float>}                     -> also used as hub "earth"
  modules[]          = {kind, mass_t, import_cost, power_gen_kw, power_draw_kw, heat_reject_kw, ...}
                                                                -> + dry_mass_t, build_cost_usd, heat_rejection_kw
  earth_spaceports[] (lat_deg, min/max_azimuth_deg, ...)        -> spaceports
  nodes[] (body_id earth, kind orbital, orbital_elements.a/inc) -> earth_orbital_shells
  economy.company.max_credit_line                               -> economy.credit.base_ceiling_usd
  (no blueprints)                                               -> left absent: the controller falls back to the
                                                                   quickstart starter (STARTER_FALLBACK)
"""
from __future__ import annotations

import copy

EARTH_R_KM = 6378.137
ASK_SPREAD = 1.07          # docs: ask = 1.07 x mid (before AMM impact); the real catalog gives one price per commodity


def _price(v) -> dict:
    if isinstance(v, dict):
        return v
    try:
        mid = float(v)
    except (TypeError, ValueError):
        return {}
    # the real catalog gives one number per commodity; treat it as mid and price buys at the documented spread
    return {"mid": mid, "ask": round(mid * ASK_SPREAD, 4), "bid": mid}


def normalize_catalog(cat: dict) -> dict:
    if not isinstance(cat, dict):
        return cat
    c = copy.deepcopy(cat)
    # spot prices
    hubs = c.get("spot_prices_by_hub")
    if isinstance(hubs, dict):
        c["spot_prices_by_hub"] = {h: ({k: _price(v) for k, v in (p or {}).items()} if isinstance(p, dict) else p)
                                   for h, p in hubs.items()}
    else:
        c["spot_prices_by_hub"] = {}
    earth = c.get("spot_prices_earth")
    if isinstance(earth, dict) and "earth" not in c["spot_prices_by_hub"]:
        c["spot_prices_by_hub"]["earth"] = {k: _price(v) for k, v in earth.items()}
    # modules
    econ_co = ((c.get("economy") or {}).get("company") or {})
    markup = float(econ_co.get("earth_import_markup") or 1.0)
    mods = c.get("modules")
    if isinstance(mods, dict):
        mods = [{"kind": k, **(v or {})} for k, v in mods.items()]
    out = []
    for m in mods or []:
        m = dict(m)
        if m.get("dry_mass_t") is None and m.get("mass_t") is not None:
            m["dry_mass_t"] = float(m["mass_t"])
        if m.get("build_cost_usd") is None and m.get("import_cost") is not None:
            m["build_cost_usd"] = float(m["import_cost"]) * markup     # conservative: Earth import markup applied
        if m.get("heat_rejection_kw") is None and m.get("heat_reject_kw") is not None:
            m["heat_rejection_kw"] = m["heat_reject_kw"]
        out.append(m)
    c["modules"] = out
    # spaceports
    if not c.get("spaceports") and isinstance(c.get("earth_spaceports"), list):
        c["spaceports"] = c["earth_spaceports"]
    # Earth orbital shells
    if not c.get("earth_orbital_shells") and isinstance(c.get("nodes"), list):
        shells = []
        for n in c["nodes"]:
            if n.get("body_id") != "earth" or n.get("kind") != "orbital":
                continue
            oe = n.get("orbital_elements") or {}
            a = oe.get("a")
            if a is None:
                continue
            shells.append({"id": n["id"], "kind": "earth_orbit", "semi_major_axis_km": float(a),
                           "altitude_km": float(a) - EARTH_R_KM, "inclination_deg": float(oe.get("inc_deg") or 0.0),
                           "market_hub": bool(n.get("is_market_hub")), "name": n.get("name"),
                           "ambient_temp_k": n.get("ambient_temp_k")})
        c["earth_orbital_shells"] = shells
    # credit
    econ = c.setdefault("economy", {}) if isinstance(c.get("economy"), dict) else c.setdefault("economy", {})
    cred = econ.setdefault("credit", {}) if isinstance(econ, dict) else {}
    if isinstance(cred, dict) and econ_co.get("max_credit_line") and not cred.get("base_ceiling_usd"):
        cred["base_ceiling_usd"] = float(econ_co["max_credit_line"])
        cred.setdefault("post_orbit_ceiling_usd", 2_500_000.0)    # DOC: $2.5M after first Earth orbit
        if econ_co.get("credit_interest_per_tick") is not None:
            cred.setdefault("interest_per_tick", float(econ_co["credit_interest_per_tick"]))
    return c


def normalize_rfps(data: dict, my_company_id: str | None = None) -> dict:
    """Real /v1/rfps rows {id, target_node, payout, deadline_tick, bid_deadline_tick, winners, my_bid, ...} -> the
    fields the RFP bidder reads (rfp_id, node_id, ceiling_usd, delivery_deadline_tick, status, winner_company_id)."""
    if not isinstance(data, dict):
        return data
    tick = data.get("tick")
    out = []
    for r in data.get("rfps") or []:
        if not isinstance(r, dict):
            continue
        if r.get("rfp_id") is None and r.get("id") is not None:
            bd = r.get("bid_deadline_tick")
            winners = r.get("winners") or r.get("awarded_bidders") or []
            win_ids = [w.get("company_id") if isinstance(w, dict) else w for w in winners]
            r = {**r, "rfp_id": r["id"], "node_id": r.get("node_id") or r.get("target_node"),
                 "ceiling_usd": r.get("ceiling_usd") if r.get("ceiling_usd") is not None else r.get("payout"),
                 "delivery_deadline_tick": r.get("delivery_deadline_tick") or r.get("deadline_tick"),
                 "winner_company_id": r.get("winner_company_id") or (my_company_id if my_company_id in win_ids else
                                                                      (win_ids[0] if win_ids else None)),
                 "status": r.get("status") or ("awarded" if win_ids else
                                               ("open" if bd is None or tick is None or tick <= bd else "closed"))}
        out.append(r)
    return {**data, "rfps": out}

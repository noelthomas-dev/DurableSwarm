#!/usr/bin/env python3
"""T+2 min triage: read the REAL catalog/prices once, decide what flies on flight 1.

    python3 playbook/catalog_triage.py --url $SPACERACE_API_URL [--token sr-...] [--out .local/triage]

Free endpoints only (health, event, catalog, market/macro, whoami). Prints, in order:
  1. match clock (end time in wall-clock), 2. home pad -> shell geometry (azimuth, plane change),
  3. fuel bill for the starter lifter, 4. modules that matter, 5. ranked revenue-bus designs that fit the
  cargo limit and the cash we can actually spend, 6. the flight-1 verdict,
and writes <out>/payload.toml (paste into team-sample/config/controller.toml) + <out>/triage.json.

Every rule here is a decision rule, not a fact: the docs do not publish module costs, masses or power, so the
numbers come from /v1/catalog on match day. Field names follow the practice server; missing fields are reported.
"""
from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import math
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "team-sample"))
try:
    from astro.azimuth import solve_corridor  # noqa: E402
except Exception:  # pragma: no cover - keep the tool usable without team-sample
    solve_corridor = None

MU = 398_600.4418
SHELL_SUNLIT = {"leo_equatorial": 0.66, "leo_return": 0.66, "leo_freeflyer": 0.66, "sso_polar": 0.93,
                "meo_ring": 0.86, "geo_ring": 0.98}           # docs ranges, mid-points; catalog value wins
DIRECT_SHELLS = ("leo_equatorial", "leo_return", "leo_freeflyer", "sso_polar")   # starter can reach directly
COMPUTE_PFLOPS = 4.5                                           # documented
COMPUTE_KW = 180.0                                             # documented


def get(url: str, token: str | None = None):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "Accept-Encoding": "identity"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


# every field the controller can send, per action kind (controller/missions.py, controller/policy.py)
SENT_FIELDS = {
    "register_blueprint": ["name", "frame", "modules"],
    "build_assembly": ["blueprint_id", "node_id", "packed", "label", "insured"],
    "launch_transit": ["assembly_id", "destination_node", "launch_azimuth_deg", "kits", "cargo"],
    "deploy_kit": ["kit_id", "label"],
    "upload_site_autonomy": ["name", "source"], "bind_site_autonomy": ["assembly_id", "program_id"],
    "set_policy": ["assembly_id", "enabled", "duty_cycle"],
    "draw_credit": ["amount"], "repay_credit": ["amount"],
    "spot_trade": ["node_id", "commodity", "delta_tonnes"],
    "refuel_assembly": ["assembly_id", "lox_tonnes", "lch4_tonnes", "lh2_tonnes"],
    "upload_flight_software": ["name", "phase", "source"],
    "bind_flight_software": ["assembly_id", "phase", "program_id"],
    "design_parametric_vehicle": ["name", "frame", "stages", "fairing", "solar_area_m2", "radiator_area_m2",
                                  "cargo_capacity_t"],
    "submit_rfp_bid": ["rfp_id", "ask_payout"],
}


def schema_check(schema) -> list[str]:
    """Compare the fields we send with GET /v1/schema (deny_unknown_fields: one unknown key rejects the batch)."""
    found = {}

    def walk(o):
        if isinstance(o, dict):
            props = o.get("properties")
            if isinstance(props, dict) and isinstance(props.get("kind"), dict) and props["kind"].get("const"):
                found[props["kind"]["const"]] = o
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(schema)
    # real match server: actions = [{kind, fields: {name: "type text"}, required: [...]}]
    for a in (schema.get("actions") if isinstance(schema, dict) and isinstance(schema.get("actions"), list) else []):
        if isinstance(a, dict) and a.get("kind") and a["kind"] not in found:
            found[a["kind"]] = {"properties": {"kind": {}, **{f: {"x-type": t} for f, t in (a.get("fields") or {}).items()}},
                                "required": list(a.get("required") or [])}
    out = []
    for kind, fields in SENT_FIELDS.items():
        o = found.get(kind)
        if o is None:
            out.append(f"{kind}: NOT IN SCHEMA")
            continue
        props = set(o.get("properties", {})) - {"kind"}
        unknown = [f for f in fields if f not in props]
        missing = [f for f in o.get("required", []) if f not in fields and f != "kind"]
        shape = ""
        if kind == "register_blueprint":
            mp = o["properties"].get("modules") or {}
            items = mp.get("items") or {}
            shape = f" modules items: {mp.get('x-type') or items.get('type') or items.get('$ref') or items.get('enum', '')}"[:120]
        if unknown or missing or shape:
            out.append(f"{kind}:" + (f" UNKNOWN fields we send {unknown}" if unknown else "")
                       + (f" REQUIRED fields we never send {missing}" if missing else "") + shape)
    return out


def money(x):
    return f"${x:,.0f}"


def macro_price(macro: dict, curve: str, fallback: float) -> tuple[float, float, float]:
    """(current_price, p_base, q_cap) from /v1/market/macro, tolerant of field names."""
    c = (macro.get("curves") or {}).get(curve) or (macro.get("macro_economy") or {}).get(curve) or {}
    p_base = float(c.get("p_base", fallback))
    price = float(c.get("current_price") or macro.get(f"{curve}_usd_per_pflop_tick")
                  or macro.get(f"{curve}_usd_per_mwh") or p_base)
    return price, p_base, float(c.get("q_cap", 0) or 0)


def implied_world_q(price: float, p_base: float, q_cap: float) -> float:
    if price <= 0 or not q_cap:
        return float("nan")
    return max(0.0, (p_base / price - 1.0) * q_cap / 0.65)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token")
    ap.add_argument("--catalog", help="use a saved catalog JSON instead of GET /v1/catalog")
    ap.add_argument("--spaceport", help="override home spaceport id (default: whoami, else Cape)")
    ap.add_argument("--cash", type=float, help="override cash (default: whoami, else catalog starting cash)")
    ap.add_argument("--reserve", type=float, default=75_000.0, help="cash kept back after fuel + kit")
    ap.add_argument("--credit-pre-orbit", type=float, default=None, help="credit usable before orbit (default catalog)")
    ap.add_argument("--rivals-pflops", type=float, default=0.0, help="assumed rival compute when we come online")
    ap.add_argument("--relaunch-cap", type=float, default=20.0, help="cargo cap of the relaunch lifter design (t)")
    ap.add_argument("--out", default=str(ROOT / ".local" / "triage"))
    a = ap.parse_args(argv)
    url = a.url.rstrip("/")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    warn = []

    health = get(f"{url}/v1/health", a.token)
    try:
        event = get(f"{url}/v1/event", a.token)
    except Exception:
        event = {}
    cat = json.load(open(a.catalog)) if a.catalog else get(f"{url}/v1/catalog", a.token)
    try:
        from controller.catalog_compat import normalize_catalog   # real-server catalog shape -> ours
        cat = normalize_catalog(cat)
    except ImportError:
        pass
    if not any(b.get("starter") or b.get("id") == "bp_starter_lifter_mk1" for b in cat.get("blueprints", []) or []):
        warn.append("catalog has no starter blueprint: controller uses the quickstart fallback (build cost unknown)")
    try:
        sc = schema_check(get(f"{url}/v1/schema", a.token))
        bad = [x for x in sc if "UNKNOWN" in x or "NOT IN SCHEMA" in x or "REQUIRED" in x]
        print("0. SCHEMA CHECK " + ("OK: every field the controller sends exists" if not bad else "!! MISMATCH"))
        for x in sc:
            print("   ", x)
        warn += [f"schema: {x}" for x in bad]
    except Exception as exc:   # noqa: BLE001
        warn.append(f"GET /v1/schema failed ({exc}): field shapes unchecked")
    (out / "catalog.json").write_text(json.dumps(cat))
    try:
        macro = get(f"{url}/v1/market/macro", a.token)
    except Exception:
        macro = {}
        warn.append("GET /v1/market/macro failed; using base prices")
    who = {}
    if a.token:
        try:
            who = get(f"{url}/v1/company/whoami", a.token)
        except Exception as e:
            warn.append(f"whoami failed: {e}")

    # ---------------------------------------------------------------- 1. clock
    tick = int(health.get("tick", 0))
    ticks = int(health.get("default_match_ticks") or cat.get("economy", {}).get("match_ticks") or 10080)
    tick_ms = float(health.get("tick_ms", 1000))
    speed = float(health.get("sim_speed", 1.0) or 1.0)
    left = max(0, ticks - tick)
    sec_left = left * tick_ms / 1000.0          # health.tick_ms is already the effective tick length
    end = dt.datetime.now() + dt.timedelta(seconds=sec_left)
    print("=" * 78)
    print(f"1. CLOCK  tick {tick}/{ticks}  tick_ms {tick_ms:g}  speed {speed:g}  -> {left} ticks left "
          f"= {sec_left/60:.1f} min, ends ~{end:%H:%M:%S} local  (companies {health.get('companies')})")
    if event:
        print(f"   event: registration_mode={event.get('registration_mode')} site_password={event.get('site_password_enabled')}"
              f" starting_cash={event.get('starting_cash')}")

    # ---------------------------------------------------------------- 2. geometry
    sps = {s["id"]: s for s in cat.get("earth_spaceports", [])}
    sp_id = a.spaceport or who.get("home_spaceport_id") or "earth_cape_canaveral"
    sp = sps.get(sp_id) or (who.get("home_spaceport") or {})
    if not sp:
        sys.exit(f"unknown spaceport {sp_id}")
    sp.setdefault("id", sp_id)
    print(f"2. HOME   {sp_id}  lat {sp.get('lat_deg')}  corridor {sp.get('min_azimuth_deg')}..{sp.get('max_azimuth_deg')}  "
          f"elev {sp.get('elevation_m')} m  mfg x{sp.get('manufacturing_cost_mult', 1)}  prop x{sp.get('propellant_cost_mult', 1)}"
          f"  clear-prob {sp.get('base_clear_weather_prob')}")
    shells = {n["id"]: n for n in cat.get("earth_orbital_shells", []) + [n for n in cat.get("nodes", []) if n.get("kind") == "earth_orbit"]}
    geo = {}
    for sid in DIRECT_SHELLS:
        sh = shells.get(sid)
        if not sh or solve_corridor is None:
            continue
        v_orb = math.sqrt(MU / float(sh.get("semi_major_axis_km", 6778.0))) * 1000.0
        cor = solve_corridor(sp, float(sh.get("inclination_deg", 0.0)), v_orb)
        sun = float(sh.get("sunlit_fraction") or SHELL_SUNLIT.get(sid, 0.66))
        geo[sid] = {"azimuth_deg": round(cor["azimuth_deg"], 3), "inc_achieved_deg": round(cor["inc_achieved_deg"], 2),
                    "dv_plane_ms": round(cor["dv_plane_ms"], 1), "sunlit": sun, "market_hub": sh.get("market_hub")}
        flag = "OK " if cor["dv_plane_ms"] < 50 else ("~  " if cor["dv_plane_ms"] < 400 else "NO ")
        print(f"   {flag}{sid:15s} az {cor['azimuth_deg']:7.2f}  inc {cor['inc_achieved_deg']:6.2f}  "
              f"plane-change {cor['dv_plane_ms']:7.1f} m/s  sunlit {sun:.2f}  hub {sh.get('market_hub')}")
    reachable = [s for s, g in geo.items() if g["dv_plane_ms"] < 400]
    if not reachable:
        warn.append("no shell within 400 m/s plane change: check the corridor table by hand")
        reachable = list(geo) or ["leo_return"]

    # ---------------------------------------------------------------- 3. fuel
    bp = next((b for b in cat.get("blueprints", []) if b.get("starter") or b.get("id") == "bp_starter_lifter_mk1"), {})
    cap_t = float(bp.get("cargo_capacity_t") or 13.5)
    order = {}
    for st in bp.get("stages", []):
        if st.get("lox_capacity_t"):
            order["lox"] = order.get("lox", 0) + st["lox_capacity_t"]
        if st.get("fuel_commodity"):
            order[st["fuel_commodity"]] = order.get(st["fuel_commodity"], 0) + st.get("fuel_capacity_t", 0)
    if not order:
        order = {"lox": 414.07, "lch4": 90.2, "lh2": 15.73}
        warn.append("starter blueprint has no per-stage capacities; using quickstart fuel order")
    hub = cat.get("spot_prices_by_hub", {})
    prices = hub.get(sp_id) or hub.get("earth") or (next(iter(hub.values())) if hub else {})
    pmult = float(sp.get("propellant_cost_mult", 1.0))
    k = 0.00026
    fuel = 0.0
    print(f"3. FUEL   starter {bp.get('id', '?')}  cargo cap {cap_t} t  build {money(bp.get('build_cost_usd', 0))}"
          f"  S1 share {bp.get('stage1_cost_share')}")
    for c, t in order.items():
        p = prices.get(c, {})
        ask = float(p.get("ask") or float(p.get("mid", 0)) * 1.07)
        amm = (math.exp(k * t) - 1) / (k * t) if t else 1.0
        cost = ask * t * amm * pmult
        fuel += cost
        print(f"   {c:5s} {t:8.2f} t x ask {ask:9.1f} x AMM avg {amm:.3f} x regional {pmult:g} = {money(cost)}")
    print(f"   fuel bill ~{money(fuel)} (if AMM state is shared across teams, later buyers pay more: watch the ask)")
    relaunch = float(bp.get("build_cost_usd", 0)) * float(sp.get("manufacturing_cost_mult", 1.0))
    relaunch_rec = relaunch * (1 - float(bp.get("stage1_cost_share", 0)) * 0.62)
    print(f"   next lifter: new {money(relaunch)}, with recovered booster {money(relaunch_rec)}; + fuel per flight")

    # ---------------------------------------------------------------- 4. modules
    mods = {m["kind"]: m for m in cat.get("modules", [])}
    need = ["frame_orbital", "compute_cluster", "solar_array", "radiator", "battery_bank", "solar_power_transmitter",
            "comms_relay", "propellant_tank", "power_beamer"]
    print("4. MODULES (mass t / cost / draw kW / gen kW / reject kW / vacuum_only)")
    for kd in need:
        m = mods.get(kd)
        if not m:
            warn.append(f"module {kd} missing from catalog")
            continue
        print(f"   {kd:24s} {m.get('dry_mass_t', '?'):>5} {money(m.get('build_cost_usd', 0)):>12} "
              f"{m.get('power_draw_kw', 0):>6} {m.get('power_gen_kw', 0):>6} {m.get('heat_rejection_kw', 0):>6}  {m.get('vacuum_only')}")
    for kd in ("compute_cluster", "solar_array", "frame_orbital"):
        if kd not in mods:
            print("   !! cannot design a compute bus without", kd)

    # ---------------------------------------------------------------- 5. bus designs
    cash = a.cash if a.cash is not None else float(who.get("cash_usd") or cat.get("economy", {}).get("starting_cash_usd") or 4e6)
    credit_pre = a.credit_pre_orbit if a.credit_pre_orbit is not None else \
        float(cat.get("economy", {}).get("credit", {}).get("base_ceiling_usd", 1_000_000))
    origination = float(cat.get("economy", {}).get("credit", {}).get("origination_fee_frac", 0.02))
    budget_cash = cash - fuel - a.reserve
    budget_credit = budget_cash + credit_pre * (1 - origination)
    price, p_base, q_cap = macro_price(macro, "orbital_compute", 620.0)
    q_world = implied_world_q(price, p_base, q_cap)
    print(f"5. BUS DESIGNS  cash {money(cash)}  spendable after fuel+reserve {money(budget_cash)}  "
          f"(+pre-orbit credit {money(credit_pre)} -> {money(budget_credit)})")
    print(f"   orbital_compute now {money(price)}/PFLOP-tick (base {money(p_base)}, q_cap {q_cap:g}, implied world supply {q_world:.1f} PFLOP)")
    designs = []
    fr, cc, sa, rd, bb = (mods.get(x) for x in ("frame_orbital", "compute_cluster", "solar_array", "radiator", "battery_bank"))
    if fr and cc and sa:
        pfl = float(cc.get("pflops", COMPUTE_PFLOPS))
        for shell in reachable:
            sun = geo.get(shell, {}).get("sunlit", 0.66)
            for n_cc, n_sa, n_rd, n_bb in itertools.product((1, 2), range(1, 9), range(0, 4), (0, 1)):
                if n_rd == 0 and rd:
                    continue
                parts = [("frame_orbital", 1), ("compute_cluster", n_cc), ("solar_array", n_sa)]
                if rd and n_rd:
                    parts.append(("radiator", n_rd))
                if bb and n_bb:
                    parts.append(("battery_bank", n_bb))
                mass = sum(float(mods[k_]["dry_mass_t"]) * n for k_, n in parts)
                cost = sum(float(mods[k_]["build_cost_usd"]) * n for k_, n in parts) * float(sp.get("manufacturing_cost_mult", 1.0))
                if mass > 0.95 * cap_t + 1e-9:          # 5% margin: kit packing/adapters are undocumented
                    continue
                draw = sum(float(mods[k_].get("power_draw_kw", 0)) * n for k_, n in parts)
                gen = float(sa.get("power_gen_kw", 0)) * n_sa * sun
                heat = float(cc.get("heat_rejection_kw", COMPUTE_KW)) * n_cc
                rej = sum(float(mods[k_].get("heat_rejection_kw", 0)) * n for k_, n in parts if k_ != "compute_cluster")
                duty = max(0.0, min(1.0, gen / draw)) if draw else 0.0
                thermal_ok = rej >= heat * duty * 0.95
                q_ours = pfl * n_cc * duty
                p_after = p_base / (1 + 0.65 * (q_world + a.rivals_pflops + q_ours) / q_cap) if q_cap else price
                rev = q_ours * p_after
                designs.append({"shell": shell, "parts": parts, "mass_t": round(mass, 2), "cost_usd": round(cost),
                                "duty": round(duty, 3), "thermal_ok": thermal_ok, "pflops": round(q_ours, 2),
                                "rev_per_tick": round(rev), "rev_per_min": round(rev * 60000.0 / tick_ms),
                                "fits_cash": cost <= budget_cash, "fits_credit": cost <= budget_credit,
                                "payback_min_on_fuel": round(fuel / max(1, rev) / 60, 1)})
    designs = [d for d in designs if d["thermal_ok"]]
    # best = most revenue we can pay for (cash first, then credit); tie-break cheaper, lighter
    ranked = sorted(designs, key=lambda d: (-int(d["fits_cash"]), -int(d["fits_credit"]), -d["rev_per_tick"], d["cost_usd"],
                                            geo.get(d["shell"], {}).get("dv_plane_ms", 0.0), d["mass_t"]))
    seen = set()
    shown = 0
    for d in ranked:
        key = (d["shell"], d["rev_per_tick"], d["cost_usd"])
        if key in seen:
            continue
        seen.add(key)
        tag = "CASH  " if d["fits_cash"] else ("CREDIT" if d["fits_credit"] else "TOO $$")
        print(f"   {tag} {d['shell']:15s} {'+'.join(f'{n}x{k_}' for k_, n in d['parts']):60s} {d['mass_t']:5.1f} t "
              f"{money(d['cost_usd']):>11}  duty {d['duty']:.2f}  {money(d['rev_per_tick'])}/tick = {money(d['rev_per_min'])}/min")
        shown += 1
        if shown >= 8:
            break
    best = next((d for d in ranked if d["fits_cash"]), None) or next((d for d in ranked if d["fits_credit"]), None)

    # relaunch bus for the 20 t lifter (same stages as the starter, cargo_capacity_t 20: verify its price!)
    relaunch_best = None
    if fr and cc and sa and rd:
        cap20 = a.relaunch_cap
        launch_leak = relaunch + fuel
        cands = []
        for shell in reachable:
            sun = geo.get(shell, {}).get("sunlit", 0.66)
            # retrograde SSO costs ~1 km/s of Earth rotation: the twin lifts only ~15 t there (Kodiak 75/108 at 16-20 t)
            shell_cap = min(cap20, 15.0) if geo.get(shell, {}).get("inc_achieved_deg", 0) > 90 else cap20
            for n_sa, n_rd in itertools.product(range(1, 12), range(1, 4)):
                parts = [("frame_orbital", 1), ("compute_cluster", 1), ("solar_array", n_sa), ("radiator", n_rd)]
                mass = sum(float(mods[k_]["dry_mass_t"]) * n for k_, n in parts)
                if mass > 0.95 * shell_cap:
                    continue
                cost = sum(float(mods[k_]["build_cost_usd"]) * n for k_, n in parts) * float(sp.get("manufacturing_cost_mult", 1.0))
                draw = sum(float(mods[k_].get("power_draw_kw", 0)) * n for k_, n in parts)
                duty = max(0.0, min(1.0, float(sa.get("power_gen_kw", 0)) * n_sa * sun / draw))
                rej = float(mods["radiator"].get("heat_rejection_kw", 0)) * n_rd
                if rej < float(cc.get("heat_rejection_kw", COMPUTE_KW)) * duty * 0.95:
                    continue
                rev = float(cc.get("pflops", COMPUTE_PFLOPS)) * duty * price
                cands.append({"shell": shell, "parts": parts, "mass_t": round(mass, 2), "cost_usd": round(cost),
                              "duty": round(duty, 3), "rev_per_tick": round(rev),
                              "rev_per_musd": round(rev / ((cost + launch_leak) / 1e6), 1)})
        # money available at the first relaunch: cash after flight 1 + post-orbit credit headroom, minus lifter + fuel
        post_credit = float(cat.get("economy", {}).get("credit", {}).get("post_orbit_ceiling_usd", 2_500_000))
        best1 = next((d for d in ranked if d["fits_cash"]), None) or next((d for d in ranked if d["fits_credit"]), None)
        spent1 = fuel + (best1["cost_usd"] if best1 else 0.0)
        pool = cash - spent1 + post_credit * (1 - origination) - launch_leak - a.reserve
        rate1 = best1["rev_per_tick"] if best1 else 0.0
        for d in cands:
            short = d["cost_usd"] - pool
            d["affordable_after_ticks"] = 0 if short <= 0 else (round(short / rate1) if rate1 > 0 else None)
        cands.sort(key=lambda d: (-d["rev_per_musd"], geo.get(d["shell"], {}).get("dv_plane_ms", 0.0), d["mass_t"]))
        print(f"   money for relaunch-1 right after flight 1: {money(pool)} (flight-1 revenue {money(rate1)}/tick)")
        cheap = [d for d in cands if d["affordable_after_ticks"] == 0]
        if not rate1 and cheap:
            cands = cheap + [d for d in cands if d not in cheap]     # flight 1 earns nothing: pick what we can buy now
        print(f"   RELAUNCH BUS (lifter20, cap {cap20} t; launch leakage lifter+fuel {money(launch_leak)}): best revenue per $")
        for d in cands[:4]:
            eta = d["affordable_after_ticks"]
            eta_s = "now" if eta == 0 else ("never (no revenue)" if eta is None else f"after ~{eta} ticks of flight-1 revenue")
            print(f"     {d['shell']:15s} {'+'.join(f'{n}x{k_}' for k_, n in d['parts']):58s} {d['mass_t']:5.1f} t "
                  f"{money(d['cost_usd']):>11} duty {d['duty']:.2f} {money(d['rev_per_tick'])}/tick  {d['rev_per_musd']}/tick per $M  affordable {eta_s}")
        relaunch_best = cands[0] if cands else None

    # ---------------------------------------------------------------- 6. verdict
    print("6. VERDICT")
    if who.get("reached_orbit") or float(who.get("orbital_compute_revenue_usd") or 0) > 0:
        print("   !!! MID-MATCH RE-RUN: we are already in orbit. The flight-1 verdict below compares a flight-1 bus with "
              "today's cash and is NOT a recommendation; do not merge payload.toml. For relaunch/crowding decisions use "
              "playbook/crowding.py and section 5's relaunch bus.")
    if best:
        credit_need = max(0.0, best["cost_usd"] - budget_cash + 50_000) if not best["fits_cash"] else 0.0
        reasons = []
        if best["payback_min_on_fuel"] > 15:
            reasons.append(f"fuel payback {best['payback_min_on_fuel']} min > 15")
        if credit_need > 950_000:
            reasons.append(f"credit draw ~{money(credit_need)} > $950,000")
        if warn:
            reasons.append(f"{len(warn)} WARN line(s) below: read them first")
        print("   >>> " + ("GO: branch A (bus on flight 1)" if not reasons else
                          "CAPTAIN CHECK: branch A proposed but " + "; ".join(reasons)))
        need_credit = not best["fits_cash"]
        credit_draw = round(best["cost_usd"] - budget_cash + 50_000, -3) if need_credit else 0.0
        print(f"   FLY A REVENUE KIT ON FLIGHT 1: {best['shell']}, {best['mass_t']} t, {money(best['cost_usd'])}, "
              f"~{money(best['rev_per_min'])}/real-min at today's price. Fuel pays back in {best['payback_min_on_fuel']} min.")
        if need_credit:
            print(f"   needs pre-orbit credit: ~{money(credit_draw)}; the controller draws the exact shortfall right before the kit build")
        dest = best["shell"]
        az = geo.get(dest, {}).get("azimuth_deg")
        mods_toml = ", ".join(f'{{kind = "{k_}", count = {n}}}' for k_, n in best["parts"] if k_ != "frame_orbital")
        toml = (f'[launch]\ndestination_node = "{dest}"\npayload_t = {best["mass_t"]}\n\n'
                f'[payload]\nenabled = true\nname = "compute-bus"\nframe = "frame_orbital"\nmodules = [{mods_toml}]\n'
                f'site_script = "site_sw/site_fdir_v1.py"\ninsured = false\nduty_cycle = 1.0\n'
                f'draw_credit_usd = -1   # auto: borrow only the shortfall right before the kit build\n'
                f'cash_reserve_usd = 75000\n\n'
                + (f'relaunch_modules = [{", ".join(f"{{kind = \"{k_}\", count = {n}}}" for k_, n in relaunch_best["parts"] if k_ != "frame_orbital")}]\n'
                   if relaunch_best else '')
                + f'\n[relaunch]\nenabled = true\nmode = "afford"   # next bus as soon as cash + credit covers lifter + fuel + kit\n'
                f'every_ticks = 5\nmax_missions = 6   # Captain raises at checkpoint 2\n'
                + ('design_file = "designs/lifter20.json"   # starter stages, cargo_capacity_t 20 (twin: 20 t ok at prograde pads)\n'
                   if relaunch_best else '')
                + f'\n[qualify]\nsweep_payloads = [0.0, {cap_t}, {a.relaunch_cap}]\n')
        (out / "payload.toml").write_text(toml)
        print(f"   azimuth {az}; controller config written to {out / 'payload.toml'}:")
        print("   " + toml.replace("\n", "\n   "))
    else:
        cheapest = min(designs, key=lambda d: d["cost_usd"]) if designs else None
        if cheapest:
            print(f"   cheapest flight-1 bus {money(cheapest['cost_usd'])} is {money(cheapest['cost_usd'] - budget_credit)} over "
                  f"cash + pre-orbit credit (reserve {money(a.reserve)}; lower --reserve to test)")
        print("   >>> NO-GO: branch " + ("C (compute out of reach)" if (not relaunch_best or relaunch_best.get(
            "affordable_after_ticks") is None) else "B (flight 1 empty, Lifter-20 bus once affordable)"))
        if not relaunch_best or relaunch_best.get("affordable_after_ticks") is None:
            print("   !! COMPUTE OUT OF REACH at these prices (no bus now, none affordable after an empty flight 1).")
            print("      Branch C: fly flight 1 empty (credit -> $2.5M), turn on the [rfp] bidder at T+10 (LEO/SSO deliveries),")
            print("      and re-run triage after each award; build the first bus when cash + credit covers it.")
        if not relaunch_best:
            dest0 = next((sid for sid, g in sorted(geo.items(), key=lambda kv: kv[1]["dv_plane_ms"])), "leo_return")
            (out / "payload.toml").write_text(
                f'[launch]\ndestination_node = "{dest0}"\npayload_t = 0.0\n\n[payload]\nenabled = false   # branch C: no bus design possible\n\n'
                f'[relaunch]\nenabled = false\n')
            print(f"   controller config (empty flight 1, no relaunch) written to {out / 'payload.toml'}")
        print("   NO compute bus fits cargo + budget for flight 1. Fly flight 1 EMPTY (unlocks the $2.5M credit line)"
              + ("; the controller then relaunches with the Lifter-20 bus above as soon as cash + credit allows."
                 if relaunch_best else "; no bus can be designed from this catalog (branch C)."))
        if relaunch_best:
            dest = relaunch_best["shell"]
            mods_toml = ", ".join(f'{{kind = "{k_}", count = {n}}}' for k_, n in relaunch_best["parts"] if k_ != "frame_orbital")
            toml = (f'[launch]\ndestination_node = "{dest}"\npayload_t = 0.0\n\n'
                    f'[payload]\nenabled = true\nfirst_flight = false   # triage NO-GO: flight 1 flies empty\n'
                    f'name = "compute-bus"\nframe = "frame_orbital"\nmodules = [{mods_toml}]\nrelaunch_modules = [{mods_toml}]\n'
                    f'site_script = "site_sw/site_fdir_v1.py"\ninsured = false\nduty_cycle = 1.0\ndraw_credit_usd = -1\n'
                    f'cash_reserve_usd = 75000\n\n[relaunch]\nenabled = true\nmode = "afford"\nevery_ticks = 5\nmax_missions = 6\n'
                    f'design_file = "designs/lifter20.json"\n\n[qualify]\nsweep_payloads = [0.0, {cap_t}, {a.relaunch_cap}]\n')
            (out / "payload.toml").write_text(toml)
            print(f"   controller config written to {out / 'payload.toml'}:")
            print("   " + toml.replace("\n", "\n   "))
    for w in warn:
        print("   WARN:", w)
    print("   (verdict line starts with >>> ; branch A = bus on flight 1, B = empty first + bus later, C = RFPs first)")
    (out / "triage.json").write_text(json.dumps({"health": health, "spaceport": sp_id, "geometry": geo, "fuel_usd": fuel,
                                                 "fuel_order": order, "best": best, "designs": ranked[:20], "warnings": warn},
                                                indent=1))


if __name__ == "__main__":
    main()

# preflight: if the controller launched right now with its live config, would the flight and the payload
# survive in simulation, and can we afford it? No model call. Nothing is sent to the game.
from __future__ import annotations

import json
import math
import os
import time
import tomllib
import urllib.request
from pathlib import Path

import flight_engineer as fe

MATCH_END_TICK = 10080
FUEL_EST_USD = 148_000.0        # ESTIMATE (brief): propellant for one Starter Lifter launch
LIFTER_EST_USD = 133_000.0      # ESTIMATE (brief): lifter rebuild with a recovered booster
KIT_FACTOR = 0.9                # ESTIMATE (brief): kit at 0.9 x catalog import cost
INSURED_MULT = 1.08             # controller/missions.py payload_cost(): x1.08 when payload.insured
LEO_SUNLIT = 0.66               # live SKILL 4.3: LEO sunlit fraction per tick
TICK_HOURS = 8.64
CHECK_BY_HAND = [
    "fleet gate / health gate state inside the team-controller (not visible from here)",
    "weather hold: home pad clearance and wind shear at launch time (allowed_clearance in the config)",
    "the paid stand: no site program result here is a stand result; the twin is a surrogate",
    "live collision risk and debris at the target node at arrival",
    "credit line / debt and any spend already queued in the controller",
]


def _deep(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _deep(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _sql(sql: str):
    r = fe.query_logs(sql, 20)
    if "error" in r:
        return None, r["error"]
    rows = r.get("rows")
    if isinstance(rows, dict):
        rows = rows.get("rows")
    return rows or [], None


def _file_info(ws: fe.Workspace, rel: str) -> dict:
    snap = ws.root / "baseline" / rel
    src = fe.src_team() / rel
    info = {"file": rel, "present": snap.is_file()}
    if snap.is_file():
        import hashlib
        info["sha256"] = hashlib.sha256(snap.read_bytes()).hexdigest()[:16]
    if src.is_file():
        info["source_mtime_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(src.stat().st_mtime))
    return info


def read_config(ws: fe.Workspace) -> tuple[dict, list[dict]]:
    cfg, files = {}, []
    for name in ("controller.toml", "match.toml"):       # match.toml overrides controller.toml
        f = ws.root / "baseline/config" / name
        files.append(_file_info(ws, f"config/{name}"))
        if f.is_file():
            cfg = _deep(cfg, tomllib.loads(f.read_text()))
    return cfg, files


def resolve_payload(cfg: dict, unresolved: list[str]) -> dict:
    pl = cfg.get("payload") or {}
    if not pl.get("enabled"):
        return {"enabled": False, "mass_t": float((cfg.get("launch") or {}).get("payload_t") or 0.0), "modules": []}
    kinds = [(pl.get("frame"), 1)] + [(m.get("kind"), int(m.get("count", 1))) for m in pl.get("modules") or []]
    rows, mass, cost, power = [], 0.0, 0.0, 0.0
    for kind, n in kinds:
        got, err = _sql("select json_extract(body_json,'$.mass_t'), json_extract(body_json,'$.import_cost'), "
                        "json_extract(body_json,'$.power_gen_kw'), build_cost_usd from catalog_modules "
                        f"where kind = '{str(kind).replace(chr(39), '')}'")
        r = got[0] if got else None
        if isinstance(r, dict):
            r = list(r.values())
        row = {"kind": kind, "count": n, "mass_t": r[0] if r else None, "import_cost_usd": r[1] if r else None,
               "power_gen_kw": r[2] if r else None}
        if not r or r[0] is None:
            unresolved.append(f"payload mass of module {kind!r} ({err or 'not in mission-control catalog_modules'})")
        else:
            mass += n * float(r[0])
            power += n * float(r[2] or 0.0)
        if not r or r[1] is None:
            unresolved.append(f"import cost of module {kind!r}")
        else:
            cost += n * float(r[1])
        rows.append(row)
    ok_mass = not any("payload mass" in u for u in unresolved)
    cfg_mass = (cfg.get("launch") or {}).get("payload_t")
    return {"enabled": True, "name": pl.get("name"), "modules": rows, "mass_t": round(mass, 3) if ok_mass else None,
            "config_launch_payload_t": cfg_mass, "import_cost_usd": cost, "power_gen_kw": power,
            "insured": bool(pl.get("insured")), "duty_cycle": pl.get("duty_cycle"),
            "mass_matches_config": (abs(mass - float(cfg_mass)) < 0.05) if ok_mass and cfg_mass is not None else None}


def resolve_azimuth(node: str, unresolved: list[str]) -> dict:
    rows, err = _sql("select json_extract(body_json,'$.orbital_elements.inc_deg'), "
                     "json_extract(body_json,'$.collision_risk_pct') from catalog_nodes "
                     f"where id = '{str(node).replace(chr(39), '')}'")
    r = rows[0] if rows else None
    if isinstance(r, dict):
        r = list(r.values())
    if not r or r[0] is None:
        unresolved.append(f"inclination of target node {node!r} ({err or 'not in catalog_nodes'}): launch azimuth unknown")
        return {"target_node": node, "azimuth_deg": None}
    inc, lat = float(r[0]), fe.HOME_PAD["lat"]
    x = math.cos(math.radians(inc)) / math.cos(math.radians(lat))
    if abs(x) > 1:
        dv = 2 * 7668.0 * math.sin(math.radians(lat - inc) / 2)
        return {"target_node": node, "inclination_deg": inc, "azimuth_deg": 90.0, "plane_change_deg": round(lat - inc, 2),
                "plane_change_dv_ms": round(dv), "catalog_collision_risk_pct": r[1],
                "method": f"DERIVED: inclination {inc} is below pad latitude {lat}, so the closest reachable orbit is "
                          "due east (az 90); the upper stage must pay the plane change from its margin. The "
                          "controller's own corridor solver decides the real azimuth: check by hand."}
    return {"target_node": node, "inclination_deg": inc, "azimuth_deg": round(math.degrees(math.asin(x)), 2),
            "method": f"asin(cos(inc)/cos(lat)), lat {lat} (the controller's corridor solver may differ slightly)",
            "catalog_collision_risk_pct": r[1]}


def money(cfg: dict, payload: dict, unresolved: list[str]) -> dict:
    out: dict = {}
    rows, err = _sql("select tick, cash_usd, nev, credit_debt from leaderboard where me = 1 order by tick desc limit 1")
    r = rows[0] if rows else None
    if isinstance(r, dict):
        r = list(r.values())
    if not r or r[1] is None:
        unresolved.append(f"latest cash ({err or 'no own leaderboard row'})")
        out.update(tick=None, cash_usd=None)
    else:
        out.update(tick=r[0], cash_usd=round(float(r[1]), 2), nev=r[2], credit_debt=r[3])
    kit = None
    if payload.get("enabled") and not any("import cost" in u for u in unresolved):
        kit = payload["import_cost_usd"] * KIT_FACTOR * (INSURED_MULT if payload.get("insured") else 1.0)
    elif not payload.get("enabled"):
        kit = 0.0
    out["estimates"] = {"kit_usd": None if kit is None else round(kit),
                        "kit_basis": f"{KIT_FACTOR} x catalog import cost"
                                     + (f" x {INSURED_MULT} insured (controller payload_cost)" if payload.get("insured") else ""),
                        "fuel_usd": FUEL_EST_USD, "lifter_rebuild_usd": LIFTER_EST_USD,
                        "note": "ESTIMATES, not quotes: fuel and lifter figures are the team's round numbers"}
    floor = float((cfg.get("payload") or {}).get("cash_reserve_usd") or 0.0)
    out["cash_floor_usd"] = floor
    out["cash_floor_basis"] = "payload.cash_reserve_usd (what the controller adds to `need`)"
    rl = cfg.get("relaunch") or {}
    out["relaunch"] = {"enabled": rl.get("enabled"), "max_missions": rl.get("max_missions"),
                       "min_cash_usd": rl.get("min_cash_usd"), "mode": rl.get("mode")}
    if kit is not None:
        out["launch_cost_usd"] = round(kit + FUEL_EST_USD + LIFTER_EST_USD)
    if out.get("cash_usd") is not None and kit is not None:
        out["cash_after_launch_usd"] = round(out["cash_usd"] - out["launch_cost_usd"])
        out["above_floor"] = out["cash_after_launch_usd"] >= floor
        out["allow_credit"] = bool((cfg.get("payload") or {}).get("allow_credit"))
        if not out["above_floor"]:
            out["credit_shortfall_usd"] = round(floor - out["cash_after_launch_usd"])
    else:
        out["cash_after_launch_usd"] = out["above_floor"] = None
    # market: what the payload sells
    factory = [str(m["kind"]) for m in payload.get("modules", []) if any(
        w in str(m["kind"]) for w in ("shipyard", "fabricat", "refiner", "foundry", "smelter"))]
    kinds = [str(m["kind"]) for m in payload.get("modules", [])]
    earns = "compute_cluster" in kinds or "solar_power_transmitter" in kinds     # classify by what earns
    if factory and not earns:
        out["sells"] = "factory_output"
        out["payback_note"] = "payback needs the return leg; not verifiable here"
        out["pays_back_before_end"] = None
        unresolved.append(f"payback of a factory payload ({', '.join(factory)}): needs the return leg; not verifiable here")
        if out.get("tick") is not None:
            out["ticks_left"] = MATCH_END_TICK - int(out["tick"])
        return out
    sells = "orbital_compute" if "compute_cluster" in kinds else (
        "beamed_energy" if "solar_power_transmitter" in kinds else None)
    if factory and earns:
        out["support_modules"] = f"{', '.join(factory)}: for repair in orbit, not priced as revenue"
    price = None
    if sells:
        rows, _ = _sql(f"select tick, current_price, saturation from macro_curves where market = '{sells}' "
                       "order by tick desc limit 1")
        if rows:
            r = list(rows[0].values()) if isinstance(rows[0], dict) else rows[0]
            price = {"tick": r[0], "price": r[1], "saturation": r[2], "source": "macro_curves"}
        else:
            rows, _ = _sql("select tick, body_json from macro_snapshots order by tick desc limit 1")
            if rows:
                r = list(rows[0].values()) if isinstance(rows[0], dict) else rows[0]
                p = _find_price(json.loads(r[1]) if isinstance(r[1], str) else r[1], sells)
                if p:
                    price = dict(p, tick=r[0], source="macro_snapshots")
    out["sells"] = sells
    if not sells:
        unresolved.append("what the payload sells (no transmitter or compute module): payback not computed")
    elif not price or price.get("price") is None:
        unresolved.append(f"current market price of {sells} (no macro data in mission-control): payback not computed")
    else:
        out["market"] = price
        if sells == "beamed_energy":
            duty = float(payload.get("duty_cycle") or 1.0)
            mwh = payload.get("power_gen_kw", 0.0) / 1000.0 * TICK_HOURS * LEO_SUNLIT * min(duty, 1.0)
            out["revenue_basis"] = (f"ESTIMATE: {payload.get('power_gen_kw')} kW generated x {TICK_HOURS} h x "
                                    f"{LEO_SUNLIT} sunlit x duty, no beam or conversion loss, price held flat")
            rev = mwh * float(price["price"])
            out["revenue_per_tick_usd"] = round(rev, 1)
            if out.get("launch_cost_usd") and rev > 0:
                out["payback_ticks"] = round(out["launch_cost_usd"] / rev)
        else:
            # MEASURED on our flight relaunch-11 (two clusters): $14,925 in ticks 6071 to 6098 at a price near $165,
            # about 3.3 x the clearing price per tick, while power-limited to about 66% duty.
            clusters = sum(int(m.get("count", 1)) for m in payload.get("modules", []) if str(m["kind"]) == "compute_cluster")
            mult = min(1.75 * clusters, 3.3)
            rev = mult * float(price["price"])
            out["compute_clusters"] = clusters
            out["revenue_basis"] = (f"MEASURED on our flights relaunch-11 (two clusters, about 3.3 x price, ticks 6071 to 6098) and "
                                    f"relaunch-12 (one cluster, about 1.75 to 1.98 x price, ticks 6410 to 6484): revenue per tick = "
                                    f"1.75 x clusters x clearing price, capped at 3.3 x price = {mult:g} x price for "
                                    f"{clusters} cluster(s), price held flat")
            out["revenue_per_tick_usd"] = round(rev, 1)
            if out.get("launch_cost_usd") and rev > 0:
                out["payback_ticks"] = round(out["launch_cost_usd"] / rev)
            if out.get("tick") is not None:
                left = MATCH_END_TICK - int(out["tick"])
                out["payback_rule"] = "revenue x (ticks left - 60) >= 1.1 x (fuel + lifter cost)"
                out["pays_back_before_end"] = rev * (left - 60) >= 1.1 * (FUEL_EST_USD + LIFTER_EST_USD)
                out["ticks_left"] = left
                return out
    if out.get("tick") is not None:
        out["ticks_left"] = MATCH_END_TICK - int(out["tick"])
        if out.get("payback_ticks") is not None:
            out["pays_back_before_end"] = out["payback_ticks"] <= out["ticks_left"]
    return out


def _find_price(obj, market: str):
    if isinstance(obj, dict):
        d = obj.get(market)
        if isinstance(d, dict) and d.get("clearing_price_usd") is not None:     # macro_economy.sectors.<market>
            return {"price": d["clearing_price_usd"], "saturation": d.get("saturation_ratio"),
                    "base_price": d.get("base_price_usd")}
        if (obj.get("market") == market or obj.get("id") == market or obj.get("commodity") == market) and \
                any(k in obj for k in ("current_price", "price")):
            return {"price": obj.get("current_price", obj.get("price")), "saturation": obj.get("saturation")}
        if isinstance(obj.get(market), dict):
            d = obj[market]
            if any(k in d for k in ("current_price", "price")):
                return {"price": d.get("current_price", d.get("price")), "saturation": d.get("saturation")}
        for v in obj.values():
            p = _find_price(v, market)
            if p:
                return p
    elif isinstance(obj, list):
        for v in obj:
            p = _find_price(v, market)
            if p:
                return p
    return None


# ---------------------------------------------------------------------------------------------- plane-change propellant
# Payload mass of each real flight (config history / blueprints). The flights table has the propellant left at SECO.
REAL_PAYLOAD_T = {"relaunch-10": 12.3, "relaunch-11": 12.3, "relaunch-12": 13.45, "relaunch-13": 13.45,
                  "relaunch-14": 12.35, "relaunch-15": 13.35, "relaunch-16": 13.35}
PLANE_MARGIN = 1.25      # the worst calibrated run must leave the server's quoted propellant plus 25%


def plane_quote_t(payload_t: float, plane_change_deg: float) -> float:
    """The server's plane-change propellant: 258 m/s for 1.9 deg, quoted 1.55 t at 12.35 t and 1.61 t at 13.35 t,
    i.e. (exp(dv / (g0 x 455 s)) - 1) x (payload + 13.70 t)."""
    dv = 258.0 * plane_change_deg / 1.9
    return (math.exp(dv / (9.80665 * 455.0)) - 1.0) * (payload_t + 13.70)


def plane_change_verdict(payload_t: float, plane_change_deg: float, nominal_median_t: float, worst_twin_t: float,
                         cal: list[dict]) -> dict:
    """cal: real flights [{label, payload_t, twin_t, real_t, outcome}]. The twin's 'margin' IS upper-stage propellant
    at SECO, but the twin is optimistic: bias = median(twin - real) over the successful flights, and the worst real
    shortfall against the bias-corrected twin (relaunch-16) is applied to the nominal run."""
    ok = [c for c in cal if c.get("outcome") == "success"]
    need = PLANE_MARGIN * plane_quote_t(payload_t, plane_change_deg)
    if len(ok) < 3:
        return {"pass": False, "required_t": round(need, 2), "calibrated_worst_t": None,
                "why": f"only {len(ok)} real flights to calibrate against (need 3): propellant at SECO cannot be trusted"}
    diffs = sorted(c["twin_t"] - c["real_t"] for c in ok)
    bias = diffs[len(diffs) // 2] if len(diffs) % 2 else (diffs[len(diffs) // 2 - 1] + diffs[len(diffs) // 2]) / 2
    worst_resid = min(0.0, min(c["real_t"] - (c["twin_t"] - bias) for c in cal))
    worst = min(worst_twin_t - bias, nominal_median_t - bias + worst_resid)
    return {"pass": worst >= need, "required_t": round(need, 2), "quoted_t": round(need / PLANE_MARGIN, 2),
            "calibrated_worst_t": round(worst, 2), "calibrated_nominal_t": round(nominal_median_t - bias, 2),
            "twin_bias_t": round(bias, 2), "worst_real_shortfall_t": round(worst_resid, 2),
            "twin_nominal_median_t": round(nominal_median_t, 2), "twin_worst_run_t": round(worst_twin_t, 2)}


def plane_change_check(ws, tw, name: str, src: str, payload_t: float, az: dict, seeds: int) -> dict:
    lat, elev = fe.HOME_PAD["lat"], fe.HOME_PAD["elev"]

    def twin(mass, azimuth, n, shear=0.0):
        r = fe.test_ascent(tw, ws, name, src, "ascent", mass, azimuth, n, lat, elev, shear=shear)
        left = sorted(x["upper_fuel_left_t"] for x in r["runs"] if x["outcome"] == "orbit_achieved")
        return (left[len(left) // 2], left[0], len(left), r["seeds"]) if left else (0.0, 0.0, 0, r["seeds"])

    rows, err = _sql("select distinct assembly_label, to_node, outcome, propellant_remaining_t from flights "
                     "where phase = 'ascent' and propellant_remaining_t is not null")
    az_return = round(math.degrees(math.asin(math.cos(math.radians(51.64)) / math.cos(math.radians(lat)))), 2)
    cal, cache = [], {}
    for r in rows or []:
        r = list(r.values()) if isinstance(r, dict) else r
        label = str(r[0]).replace("-lifter", "")
        if label not in REAL_PAYLOAD_T or r[1] not in ("leo_return", "leo_freeflyer"):
            continue
        key = (REAL_PAYLOAD_T[label], az_return if r[1] == "leo_return" else 90.0)
        if key not in cache:
            cache[key] = twin(key[0], key[1], 12)[0]
        cal.append({"label": label, "to": r[1], "payload_t": key[0], "twin_t": round(cache[key], 2), "real_t": round(float(r[3]), 2),
                    "outcome": r[2]})
    n = max(seeds, 60)
    med, worst, ok_runs, total = twin(payload_t, az["azimuth_deg"], n)
    for shear in (15.0, 30.0):                       # wind dispersion: the controller launches up to 30 m/s shear
        _m, w, o, t = twin(payload_t, az["azimuth_deg"], n, shear)
        worst, ok_runs, total = min(worst, w), ok_runs + o, total + t
    out = plane_change_verdict(payload_t, az["plane_change_deg"], med, worst, cal)
    out.update(payload_t=payload_t, sweep_runs=total, sweep_orbit_ok=ok_runs, shears_ms=[0.0, 15.0, 30.0], calibration=cal,
               calibration_error=err,
               what_margin_is=("the twin's upper-stage propellant at SECO (stage 2 fuel when orbit is reached). It IS that "
                               "quantity, but the twin runs about twin_bias_t optimistic against the server's flights table, "
                               "and the earlier check used 20 seeds at zero wind shear with no plane-change subtraction."))
    if out.get("twin_bias_t") is not None:
        heaviest, m = None, payload_t
        spread = med - worst
        while m >= 6.0:
            mm = twin(m, az["azimuth_deg"], 8)[0]
            v = plane_change_verdict(m, az["plane_change_deg"], mm, mm - spread, cal)
            if v["pass"]:
                heaviest = round(m, 2)
                break
            m -= 0.25
        out["heaviest_passing_payload_t"] = heaviest
        out["heaviest_basis"] = "scan down in 0.25 t steps, 8 seeds each, same wind spread as the full sweep"
    return out


def decide(lint_items: list[dict], ascent: dict | None, booster: dict | None, site: dict | None, mon: dict,
           unresolved: list[str], az: dict | None = None, plane: dict | None = None) -> dict:
    """GO only if lint, ascent and site all pass and cash after launch stays above the floor. Anything a check
    needed but could not resolve is a failing item, never a silent pass."""
    fails = []
    for li in lint_items:
        if not li.get("present", True):
            fails.append({"item": f"program {li['role']}", "evidence": f"{li['file']} is missing from the snapshot"})
        elif not li["ok"]:
            fails.append({"item": f"lint {li['role']} ({li['program']})", "evidence": li["errors"][:4]})
        if li.get("missing_keys"):
            fails.append({"item": f"telemetry keys {li['role']} ({li['program']})", "evidence":
                          "reads keys the live flight computer does not supply (KeyError at T+0 on the server): "
                          + ", ".join(f"{m['key']} (line {m['line']})" for m in li["missing_keys"])})
    if ascent is None:
        fails.append({"item": "ascent sweep", "evidence": "not run: payload mass or azimuth unresolved, or lint failed"})
    elif ascent.get("orbit_rate") != 1.0:
        fails.append({"item": "ascent sweep", "evidence": f"orbit rate {ascent.get('orbit_rate')} "
                      f"({ascent.get('orbit_ok')}/{ascent.get('seeds')}); first failures: {ascent.get('failures', [])[:2]}"})
    if site is None:
        fails.append({"item": "site program", "evidence": "not run: no site program resolved, or lint failed"})
    else:
        for s in site.get("scenarios", []):
            if not s["pass"]:
                fails.append({"item": f"site scenario {s['scenario']}", "evidence":
                              f"{s['outcome']}, min health {s['min_health']}, max bus {s['max_bus_temp_k']} K, "
                              f"{s['ticks_above_335k']} ticks above 335 K; {s['faults'][:2]}"})
        if site.get("contract") not in ("ok", None, []):
            fails.append({"item": "site contract check", "evidence": site["contract"]})
    if mon.get("above_floor") is None:
        fails.append({"item": "money", "evidence": "cash after launch could not be computed (see unresolved)"})
    elif not mon["above_floor"] and mon.get("allow_credit") and mon.get("pays_back_before_end") is True:
        pass        # credit accepted by the team (payload.allow_credit): a warning below, not a failing item
    elif not mon["above_floor"] and mon.get("allow_credit"):
        fails.append({"item": "money", "evidence": f"${mon.get('credit_shortfall_usd', 0):,} of credit would be drawn "
                      "(allow_credit is on) but payback before match end is not shown"})
    elif not mon["above_floor"]:
        fails.append({"item": "money", "evidence": f"cash after launch ${mon['cash_after_launch_usd']:,} is below "
                      f"the floor ${mon['cash_floor_usd']:,.0f}"})
    warnings = []
    if mon.get("above_floor") is False and mon.get("allow_credit") and mon.get("pays_back_before_end") is True:
        warnings.append(f"credit: ${mon.get('credit_shortfall_usd', 0):,} would be drawn (allow_credit is on; the controller "
                        "checks the credit headroom before it marks a launch ready)")
    if booster is not None and booster.get("booster_rate") != 1.0:
        warnings.append(f"booster landing rate {booster.get('booster_rate')} on the twin (not part of the verdict rule)")
    if plane is not None and not plane.get("pass"):
        fails.append({"item": "plane-change propellant", "evidence": plane.get("why") or (
            f"worst calibrated run leaves {plane.get('calibrated_worst_t')} t at SECO, needs {plane.get('required_t')} t "
            f"(server quote {plane.get('quoted_t')} t + 25%); twin is {plane.get('twin_bias_t')} t optimistic, worst real "
            f"shortfall {plane.get('worst_real_shortfall_t')} t; heaviest payload that passes: {plane.get('heaviest_passing_payload_t')} t")})
    if az and az.get("plane_change_dv_ms"):
        warnings.append(f"target inclination is below the pad latitude: azimuth 90 assumed, plane change "
                        f"{az['plane_change_deg']} deg = about {az['plane_change_dv_ms']} m/s from the upper-stage margin")
    if mon.get("pays_back_before_end") is False:
        warnings.append(f"payback {mon.get('payback_ticks')} ticks exceeds the {mon.get('ticks_left')} ticks left "
                        "(NEV still counts the placed asset at 1.10x; not part of the verdict rule)")
    return {"verdict": "GO" if not fails else "NO-GO", "failing": fails, "warnings": warnings,
            "unresolved": list(unresolved)}


def run_preflight(ws: fe.Workspace, seeds: int = 20, substitute: dict | None = None) -> dict:
    """substitute: {role: candidate program name} to re-run with a candidate in place of a configured program."""
    substitute = substitute or {}
    unresolved: list[str] = []
    cfg, files = read_config(ws)
    la, pl = cfg.get("launch") or {}, cfg.get("payload") or {}
    roles = {"ascent": la.get("ascent_script"), "booster": la.get("booster_script"),
             "site": pl.get("site_script") if pl.get("enabled") else None}
    payload = resolve_payload(cfg, unresolved)
    node = la.get("destination_node")
    az = resolve_azimuth(node, unresolved) if node and node != "auto" else {"target_node": node, "azimuth_deg": None}
    if node in (None, "auto"):
        unresolved.append("target node is 'auto' or missing: the controller picks it at launch; azimuth unknown")
    tw = fe.Twins(ws)
    lint_items, names = [], {}
    for role, rel in roles.items():
        if not rel:
            if role == "site":
                unresolved.append("no site program configured (payload disabled or site_script empty)")
            continue
        if role in substitute:
            p = ws.resolve(substitute[role])
            src, names[role] = p["path"].read_text(), p["name"]
            lint_items.append({"role": role, "program": p["name"], "file": f"candidates/{p['name']}.py (SUBSTITUTED "
                               f"for {rel})", "present": True})
        else:
            info = _file_info(ws, rel)
            files.append(info)
            lint_items.append({"role": role, "program": Path(rel).stem, **info})
            if not info["present"]:
                lint_items[-1].update(ok=False, errors=["missing"])
                continue
            src, names[role] = (ws.root / "baseline" / rel).read_text(), Path(rel).stem
        l = fe.lint(tw, src, "site" if role == "site" else role)
        errs = l["repo_lint_vm"] + l["flight_engineer_vm_check"]
        lint_items[-1].update(ok=not errs, errors=errs, source_bytes=l["source_bytes"],
                              keys_read=sorted({k["key"] for k in fe.telem_keys_read(src)}) if not l["repo_lint_vm"] else None,
                              missing_keys=l["telemetry_keys_missing_live"])
    lint_ok = {li["role"]: li.get("ok") for li in lint_items}
    ascent = booster = site = None
    mass, azd = payload.get("mass_t"), az.get("azimuth_deg")
    if mass is not None and azd is not None:
        if lint_ok.get("ascent"):
            ascent = fe.run_battery(ws, names["ascent"], kind="ascent", payload_t=mass, azimuth=azd, seeds=seeds)
        if lint_ok.get("booster") and lint_ok.get("ascent") and roles["ascent"]:
            tw2 = fe.Twins(ws)
            bsrc = ws.resolve(names["booster"])["path"].read_text()
            asrc = ws.resolve(names["ascent"])["path"].read_text()
            booster = _booster(tw2, asrc, bsrc, mass, azd, min(seeds, 10))
    if lint_ok.get("site") is not None and "site" in names:
        rep = fe.run_battery(ws, names["site"], kind="site")
        site = rep if "scenarios" in rep else None
    mon = money(cfg, payload, unresolved)
    plane = None
    if ascent is not None and az.get("plane_change_deg") and ascent.get("orbit_rate") == 1.0:
        plane = plane_change_check(ws, fe.Twins(ws), names["ascent"], ws.resolve(names["ascent"])["path"].read_text(), mass, az, seeds)
    verdict = decide(lint_items, ascent, booster, site, mon, unresolved, az, plane)
    site_rel = roles.get("site") or "<site program>"
    stand = {"note": "NOT SENT. A teammate may approve these paid requests; flight-engineer never sends them.",
             "site": {"method": "POST", "path": "/v1/company/test-stand/autonomy", "cost_usd": 750,
                      "body": {"code": f"<contents of team-sample/{site_rel}>", "scenario": "high_heat", "ticks": 72},
                      "body_note": "field names per live SKILL.md 'Qualification Stand Request Bodies' (code; "
                                   "scenario and ticks: confirm against that section before sending)"},
             "flight": {"method": "POST", "path": "/v1/company/test-stand/flight", "cost_usd": 2000,
                        "body": {"blueprint_id": la.get("blueprint_id"), "phase": "ascent",
                                 "spaceport_id": "earth_tanegashima", "launch_azimuth_deg": azd,
                                 "payload_mass_t": mass, "script": f"<contents of {lint_ok and next((li['file'] for li in lint_items if li['role'] == 'ascent'), None)}>",
                                 "booster_script": f"<contents of {next((li['file'] for li in lint_items if li['role'] == 'booster'), None)}>"}}}
    brief = lambda r, keys: None if r is None else {k: r.get(k) for k in keys}   # noqa: E731
    rep = {"run_id": ws.run_id, "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "question": "if the controller launched now with its live config, would flight and payload survive in "
                       "simulation, and can we afford it?",
           **verdict,
           "what_would_fly": {"target": az, "blueprint_id": la.get("blueprint_id"), "payload": payload,
                              "programs": roles, "substituted": substitute, "duty_cycle": pl.get("duty_cycle"),
                              "cash_floor_usd": mon.get("cash_floor_usd"), "relaunch": mon.get("relaunch"),
                              "allowed_clearance": la.get("allowed_clearance")},
           "files": files, "lint": lint_items,
           "ascent": brief(ascent, ("program", "site", "payload_t", "seeds", "orbit_ok", "orbit_rate",
                                    "propellant_margin_t", "peak_q_pa_max", "peak_g_max", "failures")),
           "booster": booster, "plane_change": plane,
           "site": brief(site, ("program", "scenarios", "contract", "summary")),
           "money": mon, "check_by_hand": CHECK_BY_HAND, "paid_stand_request": stand}
    ws.write("reports/preflight.json", json.dumps(rep, indent=1, default=str))
    ws.write("reports/preflight.md", to_markdown(rep))
    return rep


def _booster(tw, asrc: str, bsrc: str, mass: float, az: float, seeds: int) -> dict:
    fl, runs = tw.flight, []
    for seed in range(1, seeds + 1):
        r = fl.simulate_ascent(tw.vm.Program(asrc, "step", "flight"), lat_deg=fe.HOME_PAD["lat"], azimuth_deg=az,
                               elevation_m=fe.HOME_PAD["elev"], payload_t=mass, disp=fl.Dispersion.from_seed(seed),
                               booster_program=tw.vm.Program(bsrc, "step", "flight"))
        runs.append((r.outcome, r.booster.outcome if r.booster else "not_run",
                     r.booster.diagnostic if r.booster else ""))
    ok = [x for x in runs if x[0] == "orbit_achieved"]
    landed = [x for x in ok if x[1] == "landed"]
    return {"seeds": seeds, "booster_landed": len(landed), "booster_rate": len(landed) / len(ok) if ok else 0.0,
            "failures": [x for x in ok if x[1] != "landed"][:3]}


def to_markdown(rep: dict) -> str:
    w, mon = rep["what_would_fly"], rep["money"]
    L = [f"# Preflight {rep['run_id']}: {rep['verdict']}", "", f"Generated {rep['generated_utc']}. Simulation only; "
         "nothing was sent to the game.", "", "## Failing items", ""]
    L += [f"- **{f['item']}**: {f['evidence']}" for f in rep["failing"]] or ["- none"]
    L += ["", "## Warnings", ""] + ([f"- {x}" for x in rep["warnings"]] or ["- none"])
    L += ["", "## Could not be resolved (not guessed)", ""] + ([f"- {x}" for x in rep["unresolved"]] or ["- nothing"])
    p = w["payload"]
    L += ["", "## What would fly", "", f"- target `{w['target'].get('target_node')}`, azimuth "
          f"{w['target'].get('azimuth_deg')} deg (inclination {w['target'].get('inclination_deg')})",
          f"- payload `{p.get('name')}`: {p.get('mass_t')} t (config launch.payload_t {p.get('config_launch_payload_t')}), "
          f"modules {[(m['kind'], m['count']) for m in p.get('modules', [])]}",
          f"- programs: {w['programs']}; substituted: {w['substituted'] or 'none'}",
          f"- duty {w['duty_cycle']}, cash floor ${w['cash_floor_usd']:,.0f}, relaunch {w['relaunch']}", "",
          "## Evidence", ""]
    for li in rep["lint"]:
        L.append(f"- lint {li['role']} `{li['file']}` sha {li.get('sha256')} mtime {li.get('source_mtime_utc')}: "
                 f"{'ok' if li.get('ok') else 'FAIL ' + str(li.get('errors'))}; telemetry keys missing live: "
                 f"{[m['key'] for m in li.get('missing_keys') or []] or 'none'}")
    a = rep["ascent"]
    L.append(f"- ascent: {'not run' if a is None else str(a['orbit_ok']) + '/' + str(a['seeds']) + ' orbit, margin ' + str(a['propellant_margin_t'])}")
    L.append(f"- booster: {rep['booster']}")
    pc = rep.get("plane_change")
    if pc:
        L.append(f"- plane change: {'PASS' if pc.get('pass') else 'FAIL'}: calibrated worst {pc.get('calibrated_worst_t')} t at SECO "
                 f"(nominal {pc.get('calibrated_nominal_t')} t) against {pc.get('required_t')} t required; twin bias "
                 f"{pc.get('twin_bias_t')} t; {pc.get('sweep_runs')} runs at shear 0/15/30; heaviest passing payload "
                 f"{pc.get('heaviest_passing_payload_t')} t")
        L.append(f"- 'margin' is: {pc.get('what_margin_is')}")
        for c in pc.get("calibration") or []:
            L.append(f"  - {c['label']} {c['to']} {c['payload_t']} t: twin {c['twin_t']} t, real {c['real_t']} t ({c['outcome']})")
    for s in (rep["site"] or {}).get("scenarios", []):
        L.append(f"- site {s['scenario']}: {'PASS' if s['pass'] else 'FAIL'} (min health {s['min_health']}, "
                 f"max bus {s['max_bus_temp_k']} K, {s['ticks_above_335k']} ticks > 335 K)")
    if rep["site"]:
        L.append(f"- site contract: {rep['site']['contract']}")
    L += ["", "## Money (estimates labelled)", "", "```json", json.dumps(mon, indent=1, default=str), "```", "",
          "## Check by hand (the workflow cannot see these)", ""] + [f"- {x}" for x in rep["check_by_hand"]]
    L += ["", "## Paid stand request (NOT sent)", "", "```json", json.dumps(rep["paid_stand_request"], indent=1), "```", ""]
    return "\n".join(L)


def summary_text(rep: dict, limit: int = 590) -> str:
    fails = "; ".join(f["item"] for f in rep["failing"]) or "none"
    s = (f"Preflight {rep['verdict']} for {rep['what_would_fly']['payload'].get('name')} -> "
         f"{rep['what_would_fly']['target'].get('target_node')}. Failing: {fails}. "
         f"Report: flight-engineer/workspace/{rep['run_id']}/reports/preflight.md (simulation only, nothing sent).")
    return s if len(s) <= limit else s[:limit - 3] + "..."


def post_idea(rep: dict) -> dict:
    url = os.environ.get("FE_AGENT_OPS_URL", "http://agent-ops:8300").rstrip("/")
    fe.allow_host(url)
    body = {"author": "launch-director", "text": summary_text(rep), "category": "infra"}
    req = urllib.request.Request(url + "/api/ideas", method="POST", headers={"content-type": "application/json"},
                                 data=json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return {"posted": True, "status": r.status, "response": json.loads(r.read() or b"{}"), "body": body}
    except Exception as exc:  # noqa: BLE001 - report, do not hide
        return {"posted": False, "error": f"{exc} {exc.read().decode()[:200] if hasattr(exc, 'read') else ''}", "body": body}

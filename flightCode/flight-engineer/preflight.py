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
    else:
        out["cash_after_launch_usd"] = out["above_floor"] = None
    # market: what the payload sells
    factory = [str(m["kind"]) for m in payload.get("modules", []) if any(
        w in str(m["kind"]) for w in ("shipyard", "fabricat", "refiner", "foundry", "smelter"))]
    if factory:
        out["sells"] = "factory_output"
        out["payback_note"] = "payback needs the return leg; not verifiable here"
        out["pays_back_before_end"] = None
        unresolved.append(f"payback of a factory payload ({', '.join(factory)}): needs the return leg; not verifiable here")
        if out.get("tick") is not None:
            out["ticks_left"] = MATCH_END_TICK - int(out["tick"])
        return out
    sells = "beamed_energy" if any("power_transmitter" in str(m["kind"]) for m in payload.get("modules", [])) else (
        "orbital_compute" if any("compute" in str(m["kind"]) for m in payload.get("modules", [])) else None)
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
            # MEASURED on our own flights (ticks 1380 to 1400): the first bus of this kit earned about $850 per tick
            # at a $214 clearing price, so revenue per tick = 4.0 x clearing price for the first bus.
            rev = 4.0 * float(price["price"])
            out["revenue_basis"] = ("MEASURED on our flights at ticks 1380 to 1400 (about $850/tick at $214): revenue "
                                    "per tick = 4.0 x clearing price for the first bus of this kit, price held flat")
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


def decide(lint_items: list[dict], ascent: dict | None, booster: dict | None, site: dict | None, mon: dict,
           unresolved: list[str], az: dict | None = None) -> dict:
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
    elif not mon["above_floor"]:
        fails.append({"item": "money", "evidence": f"cash after launch ${mon['cash_after_launch_usd']:,} is below "
                      f"the floor ${mon['cash_floor_usd']:,.0f}"})
    warnings = []
    if booster is not None and booster.get("booster_rate") != 1.0:
        warnings.append(f"booster landing rate {booster.get('booster_rate')} on the twin (not part of the verdict rule)")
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
    verdict = decide(lint_items, ascent, booster, site, mon, unresolved, az)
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
           "booster": booster,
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

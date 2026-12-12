#!/usr/bin/env python3
# launch-director: deterministic (no model call). Watches the team-controller and, under a standing order a
# person has approved, presses the controller's own confirm button for repeat launches. Until an order is
# approved it only reports. It talks ONLY to the team-controller and to agent-ops notes; never to the game.
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTROLLER = os.environ.get("LD_CONTROLLER_URL", "http://127.0.0.1:8410")
AGENT_OPS = os.environ.get("LD_AGENT_OPS_URL", "http://127.0.0.1:8300")
ENV_FILE = Path(os.environ.get("LD_ENV_FILE", "/root/swarm-hackathon/.env"))
TEAM = Path(os.environ.get("LD_TEAM_DIR", "/root/swarm-hackathon/team-sample"))
FE = Path(os.environ.get("LD_FLIGHT_ENGINEER", HERE.parent / "flight-engineer"))
CATALOG_URL = os.environ.get("LD_CATALOG_URL", "https://space-race.durableintel.com/v1/catalog")   # public, no token
MC_URL = os.environ.get("LD_MC_URL", "http://127.0.0.1:8200")
REPEAT_TICKS = 100
SECTOR_OF = {"compute_cluster": "orbital_compute", "solar_power_transmitter": "beamed_energy"}
IMPACT_KINDS = ("orbital_collision", "debris_strike")
FINISHED = ("DONE", "FAILED")


# ---------------------------------------------------------------------------------------------- pure decision
def _data(m: dict) -> dict:
    d = m.get("data") or {}
    return json.loads(d) if isinstance(d, str) else d


def _modules(mods) -> list:
    return sorted((str(x.get("kind")), int(x.get("count", 1))) for x in (mods or []))


def deployed_ok(m: dict) -> bool:
    d = _data(m)
    return m.get("state") == "DONE" and d.get("payload") is True and not d.get("payload_dropped") \
        and not d.get("launch_without_kit") and not d.get("deploy_failed")


def recipe(m: dict, site_sha: str | None) -> dict | None:
    """What flew / would fly: flight program hashes, payload modules, site program hash. None = not knowable."""
    d = _data(m)
    if not d.get("script_hash") or not d.get("programs") or (d.get("payload_modules") and not site_sha):
        return None
    return {"script_hash": d["script_hash"], "programs": dict(sorted(d["programs"].items())),
            "modules": _modules(d.get("payload_modules")), "site_sha": site_sha if d.get("payload_modules") else None}


def sector_of(modules) -> str | None:
    kinds = [str(m.get("kind")) for m in modules or []]
    return next((SECTOR_OF[k] for k in SECTOR_OF if k in kinds), None)


def _impact_tick(imp: dict):
    if isinstance(imp.get("tick"), (int, float)):
        return int(imp["tick"])
    parts = str(imp.get("id", "")).split("-")
    return int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None


def market_gates(catalog: dict | None, node_id: str | None, sector: str | None, order: dict, tick: int) -> tuple[list, dict]:
    """Node gate + price gate from the public catalog. Returns (hold reasons, the numbers). No catalog = hold."""
    why, num = [], {"node": node_id, "sector": sector}
    if not isinstance(catalog, dict) or not isinstance(catalog.get("nodes"), list):
        return ["catalog could not be fetched or parsed: node and price gates unknown"], num
    max_risk, max_debris = float(order.get("max_risk_pct", 40)), float(order.get("max_debris_t", 15))
    quiet, min_price = int(order.get("quiet_ticks", 80)), float(order.get("min_price_usd", 90))
    node = next((n for n in catalog["nodes"] if isinstance(n, dict) and n.get("id") == node_id), None)
    if node is None or node.get("collision_risk_pct") is None or node.get("orbital_debris_t") is None:
        why.append(f"node gate: destination {node_id!r} or its risk/debris is not in the catalog")
    else:
        risk, debris = float(node["collision_risk_pct"]), float(node["orbital_debris_t"])
        hits = [i for i in catalog.get("recent_impacts") or [] if isinstance(i, dict) and i.get("node_id") == node_id
                and i.get("kind") in IMPACT_KINDS and (_impact_tick(i) is None or tick - _impact_tick(i) <= quiet)]
        num.update(risk_pct=round(risk, 1), debris_t=round(debris, 1), impacts=len(hits))
        bad = ([f"risk {risk:.0f}% > {max_risk:.0f}"] if risk > max_risk else []) \
            + ([f"debris {debris:.0f} t > {max_debris:.0f}"] if debris > max_debris else []) \
            + ([f"{len(hits)} impacts in {quiet} ticks"] if hits else [])
        if bad:
            why.append(f"node gate: {node_id} " + ", ".join(bad))
    sec = ((catalog.get("macro_economy") or {}).get("sectors") or {}).get(sector or "") or {}
    if sector is None or sec.get("clearing_price_usd") is None:
        why.append(f"price gate: no clearing price for the payload's sector ({sector})")
    else:
        num["price_usd"] = round(float(sec["clearing_price_usd"]), 1)
        if num["price_usd"] < min_price:
            why.append(f"price gate: {sector} ${num['price_usd']:.0f} < ${min_price:.0f}")
    return why, num


# ---------------------------------------------------------------------------------------------- launch-site scout
DEFAULT_CANDIDATES = ["leo_return", "leo_freeflyer"]
DEFAULT_INFO = ["geo_ring", "meo_ring", "lunar_gateway"]


def rank_nodes(catalog: dict | None, order: dict, tick: int) -> dict:
    """The node gate for every candidate destination (and, for information, the out-of-reach nodes)."""
    def one(node_id):
        why, num = market_gates(catalog, node_id, "orbital_compute", order, tick)
        why = [r for r in why if not r.startswith("price gate")]
        return {"node": node_id, "passes": not why, "reasons": why, "risk_pct": num.get("risk_pct"),
                "debris_t": num.get("debris_t"), "impacts": num.get("impacts")}
    return {"candidates": [one(n) for n in order.get("candidate_nodes") or DEFAULT_CANDIDATES],
            "info": [one(n) for n in order.get("info_nodes") or DEFAULT_INFO]}


def update_streaks(streaks: dict, ranking: dict) -> dict:
    return {r["node"]: (int(streaks.get(r["node"], 0)) + 1 if r["passes"] else 0) for r in ranking["candidates"]}


def decide_switch(ranking: dict, configured: str | None, conditions: dict, status: dict, missions: list, order: dict,
                  history: dict) -> dict:
    """Switch the controller's destination only when the configured one fails the node gate and another candidate
    has passed it on `stable_passes` consecutive passes. Never outside the candidate list."""
    tick = int(conditions.get("tick") or status.get("tick") or 0)
    cands = {r["node"]: r for r in ranking["candidates"]}
    streaks, switches = history.get("scout_streaks") or {}, history.get("scout_switches") or []
    need = int(order.get("stable_passes", 3))
    why = []
    if configured not in cands:
        why.append(f"configured destination {configured!r} is not a candidate: the scout leaves it alone")
    elif cands[configured]["passes"]:
        return {"switch_to": None, "tick": tick, "reasons": [f"configured destination {configured} passes the node gate: no switch"]}
    stable = [n for n, r in cands.items() if n != configured and r["passes"] and int(streaks.get(n, 0)) >= need]
    if not stable:
        passing = [f"{n} ({int(streaks.get(n, 0))}/{need} passes)" for n, r in cands.items() if n != configured and r["passes"]]
        why.append("no other candidate passes the node gate" if not passing else "alternate not stable yet: " + ", ".join(passing))
    if conditions.get("go"):
        why.append("a launch is confirmed")
    busy = [m.get("id") for m in missions if _data(m).get("kind") == "launch" and m.get("state") not in FINISHED]
    if busy:
        why.append(f"launch mission in progress: {', '.join(map(str, busy))}")
    if int(status.get("in_transit_count") or 0) > 0:
        why.append("a launch is in flight")
    if switches and tick - int(switches[-1].get("tick", 0)) < int(order.get("min_switch_gap_ticks", 150)):
        why.append(f"{tick - int(switches[-1]['tick'])} ticks since the last switch, min gap {order.get('min_switch_gap_ticks', 150)}")
    if len(switches) >= int(order.get("max_switches", 4)):
        why.append(f"{len(switches)} switches already, max {order.get('max_switches', 4)}")
    if not order.get("approved_by") or history.get("stop_file"):
        why.append("order not approved or STOP set (report only)")
    return {"switch_to": stable[0] if stable and not why else None, "tick": tick, "from": configured, "reasons": why}


def scout_note(ranking: dict, configured: str | None, tick: int, switched_to: str | None = None) -> str:
    def fmt(r):
        if r["risk_pct"] is None:
            return f"{r['node']} not in catalog"
        return f"{r['node']} risk {r['risk_pct']:.0f}% debris {r['debris_t']:g} t, {r['impacts']} impacts"
    parts = [f"{fmt(r)}: {'PASS' if r['passes'] else 'FAIL'}" for r in ranking["candidates"]]
    clean = [f"{r['node']} risk {r['risk_pct']:.0f}% debris {r['debris_t']:g} t" for r in ranking["info"] if r["passes"]]
    text = f"launch-site-scout tick {tick}: " + " | ".join(parts)
    if clean:
        text += " | clean but out of reach for this rocket: " + ", ".join(clean)
    text += f" | pad earth_tanegashima (fixed) | destination {configured}"
    if switched_to:
        text += f" | SWITCHED destination to {switched_to} (controller restarted; fresh stand runs before any buy)"
    return text[:500]


def edit_destination(text: str, new_node: str) -> str:
    """Replace only the destination_node line inside [launch]."""
    m = re.search(r"(?ms)^\[launch\]\s*$(.*?)(?=^\[|\Z)", text)
    if not m:
        raise ValueError("no [launch] section")
    body, n = re.subn(r'(?m)^(\s*destination_node\s*=\s*)"[^"]*"', lambda k: f'{k.group(1)}"{new_node}"', m.group(1), count=1)
    if n != 1:
        raise ValueError("no destination_node line in [launch]")
    return text[:m.start(1)] + body + text[m.end(1):]


def restart_controller() -> tuple[bool, str]:
    try:
        r = subprocess.run("cd /root/swarm-hackathon && CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps "
                           "--no-build --force-recreate team-controller", shell=True, capture_output=True, text=True, timeout=90)
        if r.returncode != 0:
            return False, (r.stdout + r.stderr).strip()[-200:]
        for _ in range(30):
            try:
                _get(f"{CONTROLLER}/health")
                return True, "controller healthy"
            except Exception:  # noqa: BLE001
                time.sleep(2)
        return False, "controller did not answer /health within 60 s"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:200]


def bring_up_controller() -> tuple[bool, str]:
    """Start the controller on the (restored) config without recreating it, then wait up to 60 s for /health."""
    try:
        r = subprocess.run("cd /root/swarm-hackathon && CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps "
                           "--no-build team-controller", shell=True, capture_output=True, text=True, timeout=90)
        if r.returncode != 0:
            return False, (r.stdout + r.stderr).strip()[-160:]
        for _ in range(30):
            if controller_healthy():
                return True, "controller healthy"
            time.sleep(2)
        return False, "controller did not answer /health within 60 s"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:160]


def controller_healthy() -> bool:
    try:
        _get(f"{CONTROLLER}/health")
        return True
    except Exception:  # noqa: BLE001
        return False


def watchdog_pass(health=controller_healthy, bring_up=bring_up_controller, now=time.time) -> dict:
    """Every pass: three consecutive failed /health checks => one bring-up, at most once per 10 minutes, and only
    while launch-when-safe-1 is armed and there is no STOP file."""
    state = _load(HERE / "state.json", {})
    wd = state.setdefault("watchdog", {"fails": 0, "last_attempt": 0.0})
    ok = health()
    wd["fails"] = 0 if ok else int(wd.get("fails", 0)) + 1
    armed = any(o.get("id") == "launch-when-safe-1" and o.get("approved_by") for o in orders()) and not (HERE / "STOP").exists()
    did = None
    if not ok and wd["fails"] >= 3 and armed and now() - float(wd.get("last_attempt", 0.0)) >= 600:
        wd["last_attempt"] = now()
        did = bring_up()
        wd["last_result"] = list(did)
        note("all", f"launch-site-scout: controller was down, bring-up attempted (result {'ok' if did[0] else 'FAILED'}: {did[1]})",
             sender="launch-site-scout")
    (HERE / "state.json").write_text(json.dumps(state, indent=1))
    return {"healthy": ok, "fails": wd["fails"], "bring_up": did}


def apply_switch(new_node: str, tick: int, order: dict, restart=restart_controller, bring_up=bring_up_controller) -> tuple[bool, str]:
    """Back up match.toml, change only the destination, verify, restart the controller. Any failure restores the backup."""
    if new_node not in (order.get("candidate_nodes") or DEFAULT_CANDIDATES):
        return False, f"{new_node} is not a candidate node"
    path = TEAM / "config/match.toml"
    backup = HERE / "backups" / f"match.toml.{tick}"
    try:
        before_text = path.read_text()
        backup.parent.mkdir(exist_ok=True)
        backup.write_text(before_text)
        before = tomllib.loads(before_text)
        path.write_text(edit_destination(before_text, new_node))
        after = tomllib.loads(path.read_text())
        la = after.get("launch") or {}
        expect = json.loads(json.dumps(before))
        expect.setdefault("launch", {})["destination_node"] = new_node
        if la.get("destination_node") != new_node or la.get("require_confirm") is not True \
                or la.get("ascent_script") != "flight_sw/ascent_v2.py" or after != expect:
            raise ValueError("config check failed after the edit (destination, require_confirm, ascent_script or another key)")
        ok, msg = restart()
        if not ok:
            path.write_text(backup.read_text())          # restore first, then get the controller back on the old config
            up_ok, up_msg = bring_up()
            return False, (f"controller restart failed: {msg} (match.toml restored from backup; bring-up on the old "
                           f"config {'ok' if up_ok else 'FAILED'}: {up_msg})")[:400]
        return True, f"destination_node = {new_node}; backup {backup.name}; {msg}"
    except Exception as exc:  # noqa: BLE001 - restore and report
        try:
            if backup.is_file():
                path.write_text(backup.read_text())
        except OSError as exc2:
            return False, f"{exc}; AND the backup could not be restored: {exc2}"
        return False, f"{exc} (match.toml restored from backup)"[:300]


def decide_when_safe(conditions: dict, status: dict, missions: list, preflight: dict | None, order: dict,
                     history: dict, catalog: dict | None) -> dict:
    """Standing order confirm_when_safe: confirm the waiting launch once node, price and clock gates are green.
    No proven earlier flight is needed (the controller runs the paid stand before it buys anything)."""
    why: list[str] = []
    tick = int(conditions.get("tick") or status.get("tick") or 0)
    ready = conditions.get("ready") or {}
    waiting_id = ready.get("mission")
    # the controller creates the mission only after the confirm: before it, only conditions.ready names the launch
    waiting = next((m for m in missions if m.get("id") == waiting_id), None)
    if not conditions.get("require_confirm"):
        why.append("controller is not waiting for a confirmation (require_confirm is off)")
    if conditions.get("go"):
        why.append("launch already confirmed")
    if not waiting_id:
        why.append("no launch is waiting for confirmation")
    if not conditions.get("can_confirm"):
        bad = [f"{c.get('name')}: {c.get('detail')}" for c in conditions.get("checks") or [] if not c.get("ok")]
        why.append("controller checks fail: " + ("; ".join(bad) or "can_confirm is false"))
    unfreeze, freeze_note = False, []
    if status.get("launch_freeze"):
        fz = status["launch_freeze"]
        fwhy = str(fz.get("why") if isinstance(fz, dict) else fz).strip()
        if fwhy.lower().startswith("rud"):
            why.append(f"launch freeze from a launch failure: a person must diagnose it ({fwhy[:100]})")
        else:       # a fault on an asset in orbit: the node gate already covers the orbit
            unfreeze = True
            category = fwhy.split(":", 1)[0].strip()[:40] or "unknown"
            freeze_note = [f"will clear the launch freeze ({category}) before confirming"]
    n_live, n_tick = history.get("assembly_count"), history.get("assembly_tick")
    if n_live is None or n_tick is None:
        why.append("live asset count unknown (mission-control query failed): cannot tell whether a bus is still alive")
    elif tick - int(n_tick) > 50:
        why.append(f"live asset count is stale (pulse at tick {n_tick}, now {tick}): cannot tell whether a bus is still alive")
    elif int(n_live) > 0:
        why.append(f"we still have {int(n_live)} live asset(s) in orbit: a second bus does not pay back (measured on our flights)")
    if int(status.get("in_transit_count") or 0) > 0:
        why.append(f"another launch is in flight (in_transit_count {status.get('in_transit_count')})")
    wd = _data(waiting) if waiting else {}
    node_id = wd.get("destination") or history.get("config_destination")
    mods = ready.get("modules") or wd.get("payload_modules")
    gate_why, num = market_gates(catalog, node_id, sector_of(mods), order, tick)
    why += gate_why
    if tick > int(order.get("latest_tick", 8600)):
        why.append(f"clock gate: tick {tick} is past latest_tick {order.get('latest_tick', 8600)}")
    mine = [c for c in history.get("confirms") or [] if c.get("order") == order.get("id")]
    cost = float(ready.get("est_cost_usd") or 0.0)
    if len(mine) >= int(order.get("max_auto_launches", 1)):
        why.append(f"limit: {len(mine)} auto launch(es) already under this order, max {order.get('max_auto_launches', 1)}")
    spent = sum(float(c.get("est_cost_usd") or 0.0) for c in mine)
    if spent + cost > float(order.get("max_auto_spend_usd", 0.0)):
        why.append(f"limit: auto spend ${spent:,.0f} + this launch ${cost:,.0f} exceeds ${float(order.get('max_auto_spend_usd', 0)):,.0f}")
    cheap_ok = not why
    if preflight is None:
        why.append("preflight not run (earlier gates decide first)")
    elif preflight.get("verdict") != "GO":
        items = "; ".join(str(f.get("item")) for f in preflight.get("failing") or []) or preflight.get("error", "no verdict")
        why.append(f"preflight {preflight.get('run_id')} is {preflight.get('verdict', 'NO-GO')}: {items}"[:300])
    armed = bool(order.get("approved_by")) and not history.get("stop_file")
    notes = (["kill switch: STOP file present (report only)"] if history.get("stop_file") else []) \
        + ([] if order.get("approved_by") else ["standing order is not approved (report only)"])
    by = (f"launch-director (order {order.get('id')}, approved by {order.get('approved_by')}; node {node_id} risk "
          f"{num.get('risk_pct')}% debris {num.get('debris_t')} t; price ${num.get('price_usd')}; preflight "
          f"{(preflight or {}).get('run_id')} GO)")
    return {"order": order.get("id"), "kind": "confirm_when_safe", "tick": tick, "mission": waiting_id,
            "action": "confirm" if not why and armed else "hold", "would_confirm": not why, "armed": armed,
            "needs_preflight": cheap_ok and preflight is None, "reasons": why + notes + freeze_note, "unfreeze": unfreeze, "gates": num,
            "est_cost_usd": cost, "by": by, "preflight": (preflight or {}).get("run_id")}


def decide(conditions: dict, status: dict, missions: list, preflight: dict | None, order: dict, history: dict,
           catalog: dict | None = None, gated: bool = False) -> dict:
    """Standing order confirm_relaunch. Returns action 'confirm' only if every rule holds AND the order is armed."""
    why: list[str] = []
    tick = int(conditions.get("tick") or status.get("tick") or 0)
    ready = conditions.get("ready") or {}
    waiting_id = ready.get("mission")
    launches = [m for m in missions if _data(m).get("kind") == "launch"]
    waiting = next((m for m in launches if m.get("id") == waiting_id), None)
    # 1. the controller has a launch waiting and its own checks pass
    if not conditions.get("require_confirm"):
        why.append("controller is not waiting for a confirmation (require_confirm is off)")
    if conditions.get("go"):
        why.append("launch already confirmed")
    if not waiting_id or waiting is None:
        why.append("no launch mission is waiting for confirmation")
    if not conditions.get("can_confirm"):
        bad = [f"{c.get('name')}: {c.get('detail')}" for c in conditions.get("checks") or [] if not c.get("ok")]
        why.append("controller checks fail: " + ("; ".join(bad) or "can_confirm is false"))
    # 2. no freeze, last finished launch DONE
    if status.get("launch_freeze"):
        fz = status["launch_freeze"]
        why.append(f"launch freeze since tick {fz.get('tick')}: {str(fz.get('why'))[:120]}" if isinstance(fz, dict)
                   else "launch freeze")
    done = [m for m in launches if m.get("state") in FINISHED and m.get("id") != waiting_id]
    if not done:
        why.append("no finished launch mission yet")
    elif done[-1].get("state") != "DONE":
        why.append(f"last finished launch {done[-1].get('id')} is {done[-1].get('state')}")
    # 3. proven recipe since the last failure
    sha = history.get("site_sha") or {}
    last_fail = max((i for i, m in enumerate(launches) if m.get("state") == "FAILED"), default=-1)
    want = recipe(waiting, sha.get(waiting_id)) if waiting else None
    proven = [m["id"] for m in launches[last_fail + 1:] if m.get("id") != waiting_id and deployed_ok(m)
              and want is not None and recipe(m, sha.get(m["id"])) == want]
    need = int(order.get("min_proven", 1))
    if waiting is not None and want is None:
        why.append("the waiting mission's program hashes (flight or site) are not known: cannot match a proven recipe")
    if len(proven) < need:
        why.append(f"proven recipe: {len(proven)} earlier deployed flight(s) with the same programs and payload since "
                   f"the last failure, need {need} (new software or hardware goes to a person)")
    # 5. limits
    mine = [c for c in history.get("confirms") or [] if c.get("order") == order.get("id")]
    cost = float(ready.get("est_cost_usd") or 0.0)
    if len(mine) >= int(order.get("max_auto_launches", 0)):
        why.append(f"limit: {len(mine)} auto launches already, max {order.get('max_auto_launches', 0)}")
    if mine and tick - int(mine[-1].get("tick", 0)) < int(order.get("min_gap_ticks", 0)):
        why.append(f"limit: {tick - int(mine[-1]['tick'])} ticks since the last auto launch, min gap {order.get('min_gap_ticks')}")
    spent = sum(float(c.get("est_cost_usd") or 0.0) for c in mine)
    if spent + cost > float(order.get("max_auto_spend_usd", 0.0)):
        why.append(f"limit: auto spend ${spent:,.0f} + this launch ${cost:,.0f} exceeds ${float(order.get('max_auto_spend_usd', 0)):,.0f}")
    if order.get("stop_after_tick") is not None and tick > int(order["stop_after_tick"]):
        why.append(f"limit: tick {tick} is past stop_after_tick {order['stop_after_tick']}")
    if gated:      # repeats must not fly into debris or a dead market either
        wd = _data(waiting) if waiting else {}
        g_why, _num = market_gates(catalog, wd.get("destination") or history.get("config_destination"),
                                   sector_of(ready.get("modules") or wd.get("payload_modules")), order, tick)
        why += g_why
    cheap_ok = not why
    # 4. fresh simulation
    if preflight is None:
        why.append("preflight not run")
    else:
        if preflight.get("verdict") != "GO":
            items = "; ".join(str(f.get("item")) for f in preflight.get("failing") or []) or preflight.get("error", "no verdict")
            why.append(f"preflight {preflight.get('run_id')} is {preflight.get('verdict', 'NO-GO')}: {items}"[:300])
        money = preflight.get("money") or {}
        if money.get("pays_back_before_end") is not True:
            why.append("preflight cannot show payback before match end"
                       + (f" ({money['payback_note']})" if money.get("payback_note") else
                          f" (payback {money.get('payback_ticks')} ticks, {money.get('ticks_left')} left)"))
    # 6. kill switch / approval
    armed = bool(order.get("approved_by")) and not history.get("stop_file")
    would = not why
    notes = []
    if history.get("stop_file"):
        notes.append("kill switch: STOP file present (report only)")
    if not order.get("approved_by"):
        notes.append("standing order is not approved (report only)")
    by = (f"launch-director (standing order {order.get('id')}, approved by {order.get('approved_by')}; preflight "
          f"{(preflight or {}).get('run_id')} GO; {len(proven)} proven flights)")
    return {"order": order.get("id"), "kind": "confirm_relaunch", "tick": tick, "mission": waiting_id,
            "action": "confirm" if would and armed else "hold", "would_confirm": would, "armed": armed,
            "needs_preflight": cheap_ok and preflight is None, "reasons": why + notes, "proven": proven,
            "est_cost_usd": cost, "by": by, "preflight": (preflight or {}).get("run_id")}


def decide_resubmit(status: dict, plans: list, order: dict, history: dict) -> dict:
    """Standing order resubmit_plan: send the approved template again with a fresh plan_id."""
    why, tick = [], int(status.get("tick") or 0)
    prefix = f"{order.get('id')}-"
    mine = sorted((p for p in plans if str(p.get("plan_id", "")).startswith(prefix)),
                  key=lambda p: p.get("received_at") or 0)
    sent = [s for s in history.get("plans_sent") or [] if s.get("order") == order.get("id")]
    if not order.get("template"):
        why.append("order has no plan template")
    if status.get("launch_freeze"):
        why.append("launch freeze")
    if mine and mine[-1].get("status") != "done":
        why.append(f"previous instance {mine[-1].get('plan_id')} is {mine[-1].get('status')}, not done")
    if float(status.get("cash_usd") or 0.0) < float(order.get("min_cash_usd", 0.0)):
        why.append(f"cash ${float(status.get('cash_usd') or 0):,.0f} below min ${float(order.get('min_cash_usd', 0)):,.0f}")
    if sent and tick - int(sent[-1].get("tick", 0)) < int(order.get("min_gap_ticks", 0)):
        why.append(f"{tick - int(sent[-1]['tick'])} ticks since the last instance, min gap {order.get('min_gap_ticks')}")
    if len(sent) >= int(order.get("max_instances", 0)):
        why.append(f"{len(sent)} instances sent, max {order.get('max_instances', 0)}")
    armed = bool(order.get("approved_by")) and not history.get("stop_file")
    notes = [] if armed else ["standing order is not approved or STOP is set (report only)"]
    plan = None
    if not why and order.get("template"):
        plan = dict(order["template"], plan_id=f"{prefix}{tick}-{len(sent) + 1}")
        plan["approval"] = {"required": True, "approved_at_tick": tick,
                            "approved_by": f"launch-director standing order {order.get('id')} (approved by {order.get('approved_by')})"}
    return {"order": order.get("id"), "kind": "resubmit_plan", "tick": tick, "action": "submit" if not why and armed else "hold",
            "would_submit": not why, "armed": armed, "reasons": why + notes, "plan": plan}


# ---------------------------------------------------------------------------------------------- I/O
def _get(url: str):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read())


def controller_token() -> str:
    """Only CONTROLLER_HTTP_TOKEN is read, at the moment of a POST. Never printed or logged."""
    tok = os.environ.get("CONTROLLER_HTTP_TOKEN")
    if tok:
        return tok
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text().splitlines():
            if line.startswith("CONTROLLER_HTTP_TOKEN="):
                return line.split("=", 1)[1].strip().strip("'\"")
    return ""


def _post(url: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    headers = {"content-type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, method="POST", headers=headers, data=json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def note(to: str, text: str, sender: str = "launch-director") -> None:
    try:
        _post(f"{AGENT_OPS}/api/notes", {"from": sender, "to": to, "text": text[:500]})
    except Exception as exc:  # noqa: BLE001 - reporting must never stop the director
        print(f"note failed: {exc}", file=sys.stderr)


_CAT = {"at": 0.0, "body": None}


def fetch_catalog() -> dict | None:
    """Public catalog, no token, cached 30 s. None when it cannot be fetched or parsed (the gates then hold)."""
    if time.time() - _CAT["at"] < 30 and _CAT["body"] is not None:
        return _CAT["body"]
    try:
        req = urllib.request.Request(CATALOG_URL, headers={"accept": "application/json"})    # no Authorization, ever
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.loads(r.read())
        _CAT.update(at=time.time(), body=body if isinstance(body, dict) else None)
        return _CAT["body"]
    except Exception as exc:  # noqa: BLE001
        print(f"catalog fetch failed: {exc}", file=sys.stderr)
        return None


def config_destination() -> str | None:
    try:
        cfg = tomllib.loads((TEAM / "config/controller.toml").read_text())
        over = tomllib.loads((TEAM / "config/match.toml").read_text())
        return (over.get("launch") or {}).get("destination_node") or (cfg.get("launch") or {}).get("destination_node")
    except (OSError, ValueError):
        return None


def site_sha_now() -> str | None:
    try:
        cfg = tomllib.loads((TEAM / "config/match.toml").read_text())
        rel = (cfg.get("payload") or {}).get("site_script")
        return hashlib.sha256((TEAM / rel).read_bytes()).hexdigest()[:16] if rel else None
    except (OSError, ValueError):
        return None


def run_preflight(tick: int) -> dict:
    rid = f"director-{tick}-{int(time.time()) % 100000}"
    try:
        subprocess.run([str(FE / "run.sh"), "--run-id", rid, "preflight"], capture_output=True, timeout=300)
        return json.loads((FE / "workspace" / rid / "reports" / "preflight.json").read_text())
    except Exception as exc:  # noqa: BLE001 - no report means NO-GO
        return {"run_id": rid, "verdict": "NO-GO", "error": f"preflight did not produce a report: {exc}"[:200], "failing": []}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def orders() -> list[dict]:
    return [o for o in (_load(f, None) for f in sorted((HERE / "standing_orders").glob("*.json"))) if o]


def report(d: dict, state: dict) -> bool:
    """One line in decisions.jsonl + a note to the agents; an unchanged decline at most once per 100 ticks."""
    # numbers inside reasons (tick counts, cash) change every loop; the decline itself is unchanged
    stable = [re.sub(r"[\d.,]+", "#", r) for r in d["reasons"]]
    sig = hashlib.sha256(json.dumps([d["order"], d["action"], d.get("mission"), stable]).encode()).hexdigest()[:12]
    last = (state.setdefault("last_report", {})).get(d["order"]) or {}
    if d["action"] == "hold" and last.get("sig") == sig and d["tick"] - int(last.get("tick", 0)) < REPEAT_TICKS:
        return False
    state["last_report"][d["order"]] = {"sig": sig, "tick": d["tick"]}
    line = {k: v for k, v in d.items() if k != "plan"}
    line["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with (HERE / "decisions.jsonl").open("a") as f:
        f.write(json.dumps(line) + "\n")
    verb = {"confirm": "CONFIRMED", "submit": "SUBMITTED"}.get(d["action"], "HOLD")
    text = f"launch-director {verb} [{d['order']}] tick {d['tick']} {d.get('mission') or ''}: " + "; ".join(d["reasons"] or ["all rules hold"])
    note("all", text)
    if d["action"] in ("confirm", "submit"):
        note("coordinator", text)
    return True


def live_assets() -> tuple[int | None, int | None]:
    """(assembly_count, tick) of the latest telemetry pulse in mission-control; (None, None) if it cannot be read."""
    try:
        code, body = _post(f"{MC_URL}/api/sql", {"sql": "SELECT tick, assembly_count FROM telemetry_pulses ORDER BY tick DESC",
                                                 "params": [], "limit": 1})
        row = body["rows"][0]
        row = [row[c] for c in body["columns"]] if isinstance(row, dict) else row
        return int(row[1]), int(row[0])
    except Exception as exc:  # noqa: BLE001
        print(f"live asset query failed: {exc}", file=sys.stderr)
        return None, None


def run_unfreeze() -> tuple[bool, str]:
    """Clear the controller's launch freeze with the controller's own command. Only called right before a confirm."""
    try:
        r = subprocess.run(["docker", "exec", "team-controller", "python", "-m", "controller", "unfreeze"],
                           capture_output=True, text=True, timeout=30)
        return r.returncode == 0, (r.stdout + r.stderr).strip()[-200:]
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:200]


def run_scout(order: dict, state: dict, history: dict, cond: dict, status: dict, missions: list, catalog, switch_runner) -> dict | None:
    """Rank the candidate destinations, maybe switch, report as launch-site-scout. Returns a hold decision when a
    switch was made or failed this pass (the confirm logic then waits for the next pass)."""
    tick = int(cond.get("tick") or status.get("tick") or 0)
    ranking = rank_nodes(catalog, order, tick)
    sc = state.setdefault("scout", {"streaks": {}, "switches": [], "last_note": {}})
    sc["streaks"] = update_streaks(sc.get("streaks") or {}, ranking)
    configured = history.get("config_destination")
    sw = decide_switch(ranking, configured, cond, status, missions, order,
                       dict(history, scout_streaks=sc["streaks"], scout_switches=sc.get("switches") or []))
    result, switched = None, None
    if sw["switch_to"]:
        ok, msg = switch_runner(sw["switch_to"], tick, order)
        if ok:
            switched = sw["switch_to"]
            sc.setdefault("switches", []).append({"tick": tick, "from": configured, "to": switched, "detail": msg})
        result = {"order": order.get("id"), "kind": "scout_switch", "tick": tick, "mission": None, "action": "hold",
                  "armed": True, "switched_to": switched, "est_cost_usd": 0.0,
                  "reasons": [f"destination switched {configured} -> {switched}: {msg}; confirm logic runs on the next pass" if ok
                              else f"destination switch to {sw['switch_to']} failed: {msg}"]}
    sig = json.dumps([[r["node"], r["passes"]] for r in ranking["candidates"]] + [configured, switched])
    last = sc.get("last_note") or {}
    if last.get("sig") != sig or tick - int(last.get("tick", 0)) >= REPEAT_TICKS:
        text = scout_note(ranking, switched or configured, tick, switched)
        note("all", text, sender="launch-site-scout")
        if switched:
            note("coordinator", text, sender="launch-site-scout")
        sc["last_note"] = {"sig": sig, "tick": tick, "text": text}
    sc["last_ranking"] = {"tick": tick, "candidates": ranking["candidates"], "switch": sw["reasons"]}
    return result


def run_once(preflight_runner=run_preflight, unfreeze_runner=run_unfreeze, switch_runner=apply_switch) -> list[dict]:
    state = _load(HERE / "state.json", {})
    history = {"confirms": state.get("confirms", []), "plans_sent": state.get("plans_sent", []),
               "site_sha": state.setdefault("site_sha", {}), "stop_file": (HERE / "STOP").exists()}
    cond, status = _get(f"{CONTROLLER}/v1/launch/conditions"), _get(f"{CONTROLLER}/v1/status")
    missions = status.get("missions") or []
    waiting = (cond.get("ready") or {}).get("mission")
    if waiting and not cond.get("go"):
        sha = site_sha_now()
        if sha:
            history["site_sha"][waiting] = sha      # what the site program is while this mission is being prepared
    out = []
    if any(o.get("kind") == "confirm_when_safe" for o in orders()):
        history["assembly_count"], history["assembly_tick"] = live_assets()
    history["config_destination"] = config_destination()
    catalog = fetch_catalog() if any(o.get("kind") in ("confirm_relaunch", "confirm_when_safe") for o in orders()) else None
    for order in orders():
        if order.get("kind") in ("confirm_relaunch", "confirm_when_safe"):
            if order["kind"] == "confirm_relaunch":
                dec = lambda pf: decide(cond, status, missions, pf, order, history, catalog, gated=True)    # noqa: E731
            else:
                dec = lambda pf: decide_when_safe(cond, status, missions, pf, order, history, catalog)      # noqa: E731
            scouted = run_scout(order, state, history, cond, status, missions, catalog, switch_runner) \
                if order["kind"] == "confirm_when_safe" and "candidate_nodes" in order else None
            d = scouted or dec(None)
            if d["needs_preflight"]:
                d = dec(preflight_runner(d["tick"]))
            if any(c.get("mission") == d["mission"] for c in state.get("confirms", [])) and d["action"] == "confirm":
                d["action"] = "hold"
                d["reasons"].append(f"mission {d['mission']} was already confirmed by the director")
            if d["action"] == "confirm" and d.get("unfreeze"):
                ok, msg = unfreeze_runner()
                d["unfreeze_result"] = {"ok": ok, "output": msg}
                if not ok:
                    d["action"] = "hold"
                    d["reasons"].append(f"could not clear the launch freeze: {msg}")
            if d["action"] == "confirm":
                code, body = _post(f"{CONTROLLER}/v1/launch/confirm", {"by": d["by"]}, controller_token())
                d["controller_reply"] = {"status": code, "failed": body.get("failed"), "ok": body.get("ok")}
                if code == 200:
                    state.setdefault("confirms", []).append({"order": order["id"], "tick": d["tick"], "mission": d["mission"],
                                                              "est_cost_usd": d["est_cost_usd"], "by": d["by"]})
                else:
                    d["action"] = "hold"
                    d["reasons"].append(f"controller refused the confirm (HTTP {code}): {body.get('failed') or body.get('error')}")
        elif order.get("kind") == "resubmit_plan":
            try:
                plans = _get(f"{CONTROLLER}/v1/plans")
                plans = plans.get("plans", plans) if isinstance(plans, dict) else plans
            except Exception:  # noqa: BLE001
                plans = []
            d = decide_resubmit(status, plans, order, history)
            if d["action"] == "submit":
                code, body = _post(f"{CONTROLLER}/v1/plans", d["plan"], controller_token())
                d["controller_reply"] = {"status": code, "ok": body.get("ok"), "error": body.get("error")}
                if code == 202 and body.get("ok"):
                    state.setdefault("plans_sent", []).append({"order": order["id"], "tick": d["tick"], "plan_id": d["plan"]["plan_id"]})
                else:
                    d["action"] = "hold"
                    d["reasons"].append(f"controller refused the plan (HTTP {code}): {body.get('error')}")
        else:
            continue
        d["reported"] = report(d, state)
        out.append(d)
    (HERE / "state.json").write_text(json.dumps(state, indent=1))
    return out


def main(argv) -> int:
    cmd = argv[0] if argv else "status"
    if cmd == "run":
        while True:
            try:
                if watchdog_pass()["healthy"]:
                    run_once()
            except Exception as exc:  # noqa: BLE001 - controller down: keep watching
                print(f"loop error: {exc}", file=sys.stderr)
            time.sleep(float(os.environ.get("LD_LOOP_SECONDS", "20")))
    if cmd == "once":
        for d in run_once():
            print(json.dumps({k: v for k, v in d.items() if k != "plan"}, indent=1))
        return 0
    if cmd in ("arm", "disarm"):
        f = HERE / "standing_orders" / f"{argv[1]}.json"
        o = json.loads(f.read_text())
        o["approved_by"] = argv[2] if cmd == "arm" else None
        o["approved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) if cmd == "arm" else None
        f.write_text(json.dumps(o, indent=1) + "\n")
        print(f"{o['id']}: approved_by = {o['approved_by']!r}" + ("  (ARMED: it will act when every rule holds)" if cmd == "arm" else "  (report only)"))
        return 0
    for o in orders():
        print(f"order {o['id']} ({o['kind']}): {'ARMED by ' + str(o['approved_by']) if o.get('approved_by') else 'report only (not approved)'}")
    print("kill switch STOP:", "PRESENT" if (HERE / "STOP").exists() else "absent")
    lines = (HERE / "decisions.jsonl").read_text().splitlines()[-6:] if (HERE / "decisions.jsonl").exists() else []
    for ln in lines:
        d = json.loads(ln)
        print(f"- {d['at']} tick {d['tick']} [{d['order']}] {d['action'].upper()} {d.get('mission') or ''}: " + "; ".join(d["reasons"])[:600])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

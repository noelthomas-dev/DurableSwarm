#!/usr/bin/env python3
"""ops-console: Mission Control console layer on top of Swarm OS + the team engine room.

    python3 app.py --serve            # HTTP 127.0.0.1:8430 + rules loop + agent swarm (systemd runs this)
    python3 app.py --selftest         # offline tests on a temp DB (no LLM calls, no server calls)

Read-only toward the match: data comes from mission-control's POST /api/sql; ops-console never sends game actions.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "onboard"))

import core  # noqa: E402
from core import ex, q, q1, file_ticket  # noqa: E402

HOST, PORT = "127.0.0.1", int(os.environ.get("OPS_PORT", "8430"))
LOOP_S = 1.0
STATE = {"snap": {}, "loop": {"iterations": 0, "worst_lag_ms": 0.0, "last_lag_ms": 0.0, "worst_body_ms": 0.0,
                              "started": time.time(), "lag_while_llm_inflight_ms": 0.0},
         "drill": None}
_lock = threading.Lock()


def swarm():
    import swarm as sw
    return sw


# ---------------------------------------------------------------- rules loop (never awaits an LLM)
def rules_tick(i: int):
    sw = swarm()
    if i % 5 == 0 or not STATE["snap"]:
        STATE["snap"] = core.snapshot()
    snap = STATE["snap"]
    if i % 5 == 0:
        notes = core.sync_sites(snap, spawn_cb=lambda sid, a: sw.spawn_site_lead(sid, a),
                                retire_cb=sw.retire_site_lead)
        for n in notes:
            sw.log_decision("SITES", "ONBOARD/SITE-SYNC", n)
        core.monitors(snap)
        tr = core.treasury_run(snap)
        if not tr.get("skipped"):
            sw.log_decision("TREASURY", "TREASURY", json.dumps(tr))
        # approval-queue deadlines (safe default)
        for p in q("SELECT * FROM gonogo_polls WHERE status IN ('AWAITING_FLIGHT','BLOCKED') AND deadline IS NOT NULL "
                   "AND deadline < ?", (time.time(),)):
            ex("UPDATE gonogo_polls SET status=?, flight_decision=?, flight_by=?, flight_at=? WHERE id=?",
               ("DEFAULT_" + p["safe_default"], p["safe_default"], "deadline safe default", time.time(), p["id"]))
            sw.log_decision("FLIGHT", "deadline", f"poll #{p['id']} deadline passed: safe default {p['safe_default']}")
    if not sw.llm().kill:
        for a, trig in sw.due_agents()[:2]:
            sw.wake(a, trig, snap)


def rules_loop():
    i = 0
    nxt = time.monotonic()
    while True:
        nxt += LOOP_S
        t0 = time.monotonic()
        try:
            rules_tick(i)
        except Exception:
            core.kv_set("loop_last_error", traceback.format_exc()[-1500:])
        body = (time.monotonic() - t0) * 1000
        sl = nxt - time.monotonic()
        if sl > 0:
            time.sleep(sl)
        lag = max(0.0, (time.monotonic() - nxt) * 1000)
        L = STATE["loop"]
        L["iterations"] = i
        L["last_lag_ms"] = round(lag + max(0.0, body - LOOP_S * 1000), 2)
        L["worst_body_ms"] = round(max(L["worst_body_ms"], body), 2)
        L["worst_lag_ms"] = round(max(L["worst_lag_ms"], lag), 2)
        try:
            if swarm().llm().inflight > 0:
                L["lag_while_llm_inflight_ms"] = round(max(L["lag_while_llm_inflight_ms"], lag), 2)
        except Exception:
            pass
        if time.monotonic() > nxt + 5:     # fell far behind: resync rather than spin
            nxt = time.monotonic()
        i += 1


# ---------------------------------------------------------------- Go/No-Go poll (+ Swarm OS Council)
VOTERS = ["WEATHER", "FIDO", "EECOM", "INCO", "PLANNER"]


def ensure_poll_cols():
    cols = {r["name"] for r in q("PRAGMA table_info(gonogo_polls)")}
    for c, t in (("council_ok", "INTEGER"), ("council_json", "TEXT"), ("deadline", "REAL"), ("safe_default", "TEXT")):
        if c not in cols:
            ex(f"ALTER TABLE gonogo_polls ADD COLUMN {c} {t}")


def open_poll(body: dict, sync: bool = False) -> dict:
    snap = STATE["snap"] or core.snapshot()
    if body.get("azimuth") is None:           # FIDO's solver fills the azimuth so every console sees the same plan
        try:
            body["azimuth"] = core.fido_evidence(snap, {"site": body.get("site"), "destination": body.get(
                "destination", "leo_return")}).get("azimuth")
        except Exception:
            pass
    pid = ex("INSERT INTO gonogo_polls(created_at,tick,kind,site,assembly_id,blueprint,azimuth,destination,payload_t,"
             "status,requested_by) VALUES(?,?,?,?,?,?,?,?,?,'VOTING',?)",
             (time.time(), snap.get("tick"), body.get("kind", "launch"),
              body.get("site") or (snap.get("pulse") or {}).get("home_spaceport_id") or "earth_tanegashima",
              body.get("assembly_id", "asm_starter_lifter_1"), body.get("blueprint", "bp_starter_lifter_mk1"),
              body.get("azimuth"), body.get("destination", "leo_return"), float(body.get("payload_t") or 0.0),
              body.get("requested_by", "api")))
    swarm().log_decision("POLL", body.get("requested_by", "api"), f"poll #{pid} opened: {json.dumps(body)[:300]}")
    t = threading.Thread(target=run_poll, args=(pid, snap), daemon=True)
    t.start()
    if sync:
        t.join(timeout=400)
    return get_poll(pid)


def run_poll(pid: int, snap: dict):
    sw = swarm()
    poll = q1("SELECT * FROM gonogo_polls WHERE id=?", (pid,))
    results = {}

    def one(c):
        try:
            results[c] = sw.console_vote(poll, c, snap)
        except Exception as e:
            results[c] = {"console": c, "vote": "NO_GO", "reason": f"console error {e!r}"[:200], "rule_vote": None,
                          "rule_reason": None, "evidence": {}, "model": "-", "source": "error"}
        r = results[c]
        ex("INSERT OR REPLACE INTO gonogo_votes(poll_id,console,vote,reason,rule_vote,rule_reason,evidence_json,model,"
           "source,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
           (pid, c, r["vote"], r["reason"], r["rule_vote"], r["rule_reason"], json.dumps(r["evidence"], default=str),
            r["model"], r["source"], time.time()))
    ths = [threading.Thread(target=one, args=(c,), daemon=True) for c in VOTERS]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=360)
    blocked = any(results.get(c, {}).get("vote") != "GO" for c in VOTERS)
    # Swarm OS Council on the same move (its contract: 3 personas, 2-of-3; rule fallback)
    pe = core.planner_evidence(snap, poll)
    fe = results.get("FIDO", {}).get("evidence", {})
    proposal = {"mission_id": f"poll-{pid}", "contracts": f"launch {poll['assembly_id']} -> {poll['destination']}",
                "expected_profit": 1.6e6, "expected_profit_note": "PLAYBOOK MOCK estimate for a free starter + bus",
                "feasible_pads": [poll["site"]] if results.get("FIDO", {}).get("vote") == "GO" else [],
                "payload_kg": (poll["payload_t"] or 0) * 1000, "payload_cap_kg": 13500,
                "deadline_margin_ticks": 10080 - (snap.get("tick") or 0), "min_deadline_margin_ticks": 400,
                "min_profit": 1e6, "credits_after": pe["cash_usd"] - pe["propellant_cost_usd"],
                "reserve_floor": pe["reserve_usd"], "azimuth": fe.get("azimuth"),
                "go_nogo_votes": {c: results.get(c, {}).get("vote") for c in VOTERS}}
    try:
        cok, cvotes = sw.council_decide(proposal)
    except Exception as e:
        cok, cvotes = False, [{"persona": "error", "vote": "reject", "reason": repr(e)[:200], "source": "error"}]
    safe_default = "GO" if (cok and not blocked) else "SCRUB"
    ex("UPDATE gonogo_polls SET status=?, council_ok=?, council_json=?, deadline=?, safe_default=? WHERE id=?",
       ("BLOCKED" if blocked else "AWAITING_FLIGHT", 1 if cok else 0, json.dumps(cvotes), time.time() + 900,
        safe_default, pid))
    sw.log_decision("POLL", "GO/NO-GO", f"poll #{pid}: " + ", ".join(f"{c}={results.get(c, {}).get('vote')}"
                                                                    for c in VOTERS) +
                    f"; Council {'approve' if cok else 'reject'}; safe default {safe_default}")


def get_poll(pid: int) -> dict | None:
    p = q1("SELECT * FROM gonogo_polls WHERE id=?", (pid,))
    if not p:
        return None
    p["votes"] = q("SELECT console, vote, reason, rule_vote, rule_reason, model, source FROM gonogo_votes WHERE "
                   "poll_id=? ORDER BY console", (pid,))
    p["council"] = json.loads(p.pop("council_json") or "null")
    p["any_nogo"] = any(v["vote"] != "GO" for v in p["votes"])
    return p


def flight_call(pid: int, body: dict) -> tuple[int, dict]:
    p = get_poll(pid)
    if not p:
        return 404, {"error": "no such poll"}
    dec = str(body.get("decision", "")).upper()
    name = str(body.get("name", "")).strip()
    if dec not in ("GO", "SCRUB") or not name:
        return 400, {"error": "need decision GO|SCRUB and name"}
    if p["status"] == "VOTING":
        return 409, {"error": "votes still coming in"}
    if p["flight_decision"]:
        return 409, {"error": f"already decided: {p['flight_decision']} by {p['flight_by']}"}
    if dec == "GO" and p["any_nogo"]:
        return 409, {"error": "blocked: at least one console voted NO_GO (FR-GONOGO-ANY); FLIGHT may only SCRUB"}
    if dec == "GO" and swarm().llm().kill:
        return 409, {"error": "kill switch on"}
    ex("UPDATE gonogo_polls SET status=?, flight_decision=?, flight_by=?, flight_at=?, flight_note=? WHERE id=?",
       ("GO_FOR_LAUNCH" if dec == "GO" else "SCRUBBED", dec, name, time.time(), body.get("note"), pid))
    swarm().log_decision("FLIGHT", name, f"poll #{pid}: {dec} " + (body.get("note") or ""))
    return 200, get_poll(pid)


# ---------------------------------------------------------------- blackout drill (SIMULATED)
def drill_blackout(step_s: float = 2.5, wait_agents: bool = True) -> str:
    import twin
    sw = swarm()
    did = time.strftime("drill-%H%M%S")
    sid = "SIM-LUNA-" + did[-6:]
    tick0 = (STATE["snap"] or {}).get("tick") or 0
    STATE["drill"] = {"id": did, "site": sid, "running": True}

    def step(n, phase, data):
        ex("INSERT OR REPLACE INTO drill_steps(drill_id,step,at,phase,json) VALUES(?,?,?,?,?)",
           (did, n, time.time(), phase, json.dumps(data, default=str)))

    def run():
        try:
            ex("INSERT INTO sites(id,assembly_id,label,node,status,authority_level,contact_state,link_tier,"
               "last_contact_tick,created_tick,budget_cash,simulated,updated_at) VALUES(?,?,?,?,'active',1,'contact',"
               "'high_gain_pass',?,?,?,1,?)", (sid, sid, "SIMULATED lunar rig", "shackleton_rim (SIM)", tick0, tick0,
                                              250000.0, time.time()))
            aid = sw.spawn_site_lead(sid, None, simulated=1)
            prog_info = core.build_site_program(sid, 1, {"plan": {"id": 7, "duty": 1.0}, "max_duty": 1.0},
                                                simulated=True)
            ex("INSERT INTO budgets(created_at,tick,site_id,kind,amount,reason,actor) VALUES(?,?,?,?,?,?,?)",
               (time.time(), tick0, sid, "cash", 250000.0, "SIMULATED drill budget", "TREASURY"))
            step(0, "SPAWN", {"site": sid, "agent": aid, "authority": "L1", "program": prog_info["path"],
                              "lint_errors": prog_info["lint_errors"], "bytes": prog_info["bytes"],
                              "note": "SIMULATED site; real template code runs in the strict local VM twin"})
            prog, src, p = twin.compile_program({"site": sid, "ver": 1, "plan": {"id": 7, "duty": 1.0},
                                                 **core.approved_onboard_params()})
            tw = twin.Twin(prog, "flare_blackout", ticks=22, start_batt=0.55)
            n = 1
            warned = False
            while not tw.done():
                row = tw.step()
                k = row["tick"]
                tick = tick0 + k
                site = q1("SELECT * FROM sites WHERE id=?", (sid,))
                contact = core.contact_from_link(row["link"], False)
                trans = []
                if 0 <= row["cme_eta"] <= 3 and not warned:
                    warned = True
                    file_ticket("blackout", "warning", f"{sid}: CME eta {row['cme_eta']:.0f} ticks; blackout expected. "
                                "Uplink plan v7 now (must land >=1 tick + light lag before loss)",
                                {"cme_eta": row["cme_eta"], "SIMULATED": True}, sid, "INCO-rules",
                                dedup=f"{did}:cme", tick=tick, simulated=1)
                    trans.append("INCO ticket: CME warning")
                if contact == "lost":
                    trans += core.set_contact(site, "lost", tick, simulated=1)
                elif site["contact_state"] == "lost":
                    log = twin.decode_log(prog.mem)
                    trans += core.set_contact(site, contact, tick, simulated=1, log_entries=log)
                    codes = [e["code"] for e in log]
                    if "SHED" in codes:
                        lv = max([e["value"] for e in log if e["code"] == "SHED"] or [0])
                        file_ticket("brownout", "warning", f"{sid}: onboard shed loads to level {lv} during blackout "
                                    f"(battery {row['batt']:.0%}); review FR-EECOM-SHED / night budget",
                                    {"log": log, "SIMULATED": True}, sid, "EECOM-rules", dedup=f"{did}:shed",
                                    tick=tick, simulated=1)
                        trans.append("EECOM ticket: brownout shed")
                    if "SEL_POWER_CYCLE" in codes:
                        file_ticket("vm_fault", "caution", f"{sid}: radiation latch-up cleared onboard by power cycle",
                                    {"SIMULATED": True}, sid, "INCO-rules", dedup=f"{did}:sel", tick=tick, simulated=1)
                        trans.append("BACKROOM ticket: SEL cycle")
                    file_ticket("site_ops", "info", f"{sid}: contact back; review downlinked onboard log "
                                f"({len(log)} events)", {"SIMULATED": True}, sid, "INCO-rules", dedup=f"{did}:back",
                                tick=tick, simulated=1)
                    trans.append("Site Lead ticket: review log")
                else:
                    core.set_contact(site, contact, tick, simulated=1)
                site = q1("SELECT * FROM sites WHERE id=?", (sid,))
                ex("UPDATE sites SET battery_kwh=?, health=?, link_tier=? WHERE id=?",
                   (row["batt"] * 2400, row["health"], row["link"], sid))
                phase = ("FLARE+BLACKOUT" if row["flare"] and contact == "lost" else "BLACKOUT" if contact == "lost"
                         else "CME WARNING" if row["cme_eta"] >= 0 else "RECOVERED" if k > 12 else "NOMINAL")
                step(n, phase, {"sim_tick": k, "tick": tick, "authority": f"L{site['authority_level']}",
                                "contact": site["contact_state"], "link": row["link"], "flare": row["flare"],
                                "cme_eta": row["cme_eta"], "battery": row["batt"], "bus_k": row["t_bus"],
                                "health": row["health"], "shed_level": row["shed"], "hold_plan": row["hold"],
                                "flare_safe": row["flare_mode"], "duty": row["cmd"].get("duty_cycle"),
                                "ops": row["ops"], "vm_error": row["err"], "transitions": trans,
                                "onboard_log_tail": twin.decode_log(prog.mem)[-4:]})
                n += 1
                time.sleep(step_s)
            res = tw.result("flare_blackout")
            step(n, "DONE", {"result": res, "authority": f"L{q1('SELECT authority_level a FROM sites WHERE id=?', (sid,))['a']}",
                             "site_logs": q("SELECT id, tick, source FROM site_logs WHERE site_id=?", (sid,))})
            n += 1
            if wait_agents:
                # the swarm reacts on its own (inbox wakes); record what it did within ~3 min
                t_end = time.time() + 180
                while time.time() < t_end:
                    time.sleep(10)
                    acts = q("SELECT id, state, last_action FROM agents WHERE id IN ('EECOM','INCO','BACKROOM',?) ",
                             (aid,))
                    if all(a["state"] == "idle" and a["last_action"] for a in acts):
                        break
                step(n, "SWARM", {"agents": q("SELECT id, model, state, last_action, last_summary, cost_usd FROM "
                                              "agents WHERE id IN ('EECOM','INCO','BACKROOM','PLANNER',?)", (aid,))})
            ex("UPDATE sites SET status='retired', retired_tick=?, retire_reason='drill finished (SIMULATED)' "
               "WHERE id=?", ((tick0 + 22), sid))
            sw.retire_site_lead(sid, "drill finished (SIMULATED site)")
        except Exception:
            step(999, "ERROR", {"trace": traceback.format_exc()[-2000:]})
        finally:
            STATE["drill"]["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return did


# ---------------------------------------------------------------- HTTP
def overview() -> dict:
    sw = swarm()
    snap = STATE["snap"] or {}
    pulse = snap.get("pulse") or {}
    agents = q("SELECT id, role, title, kind, model, state, site_id, last_action, last_summary, runs, tokens_in, "
               "tokens_out, cost_usd, simulated, retired_at FROM agents ORDER BY CASE kind WHEN 'rules' THEN 0 "
               "WHEN 'llm-council' THEN 1 ELSE 2 END, id")
    for a in agents:
        a["inbox"] = (q1("SELECT COUNT(*) n FROM tickets WHERE owner=? AND status='open'", (a["id"],)) or {})["n"]
        v = q1("SELECT poll_id, vote, reason FROM gonogo_votes WHERE console=? ORDER BY created_at DESC LIMIT 1",
               (a["id"],))
        a["last_vote"] = v
    drill = None
    if STATE["drill"]:
        did = STATE["drill"]["id"]
        drill = dict(STATE["drill"], steps=[dict(s, data=json.loads(s.pop("json"))) for s in q(
            "SELECT step, at, phase, json FROM drill_steps WHERE drill_id=? ORDER BY step", (did,))])
    return {
        "now": time.time(), "tick": snap.get("tick"), "mc_ok": snap.get("ok"), "mc_error": snap.get("error"),
        "cash": pulse.get("cash"), "home": pulse.get("home_spaceport_id"),
        "server": snap.get("server_health"), "weather": core.wx_status(),
        "loop": STATE["loop"], "llm": sw.llm().status(),
        "agents": agents,
        "sites": q("SELECT * FROM sites ORDER BY status, simulated, id"),
        "tickets": q("SELECT id, tick, subsystem, severity, site_id, owner, status, title, created_by, simulated, "
                     "resolution FROM tickets ORDER BY id DESC LIMIT 60"),
        "polls": [get_poll(p["id"]) for p in q("SELECT id FROM gonogo_polls ORDER BY id DESC LIMIT 6")],
        "rules": q("SELECT id, rule_key, version, status, title, text, proposer, approver, compiled_onboard_json, "
                   "compiled_controller_json FROM flight_rules ORDER BY status, rule_key, version DESC"),
        "budgets": q("SELECT * FROM budgets ORDER BY id DESC LIMIT 20"),
        "treasury": core.kv_get("treasury_last"),
        "proposals": q("SELECT * FROM proposals ORDER BY id DESC LIMIT 20"),
        "decisions": q("SELECT * FROM decision_log ORDER BY id DESC LIMIT 40"),
        "runs": q("SELECT id, agent_id, trigger, model, started, ended, ok, input_tokens, output_tokens, cost_usd, "
                  "error, substr(output_json,1,400) out FROM agent_runs ORDER BY id DESC LIMIT 25"),
        "spend_by_role": q("SELECT agent_id, model, COUNT(*) calls, SUM(ok) ok, SUM(input_tokens) tin, "
                           "SUM(output_tokens) tout, ROUND(SUM(cost_usd),4) cost, "
                           "ROUND(AVG(CASE WHEN ended IS NOT NULL AND ok=1 THEN ended-started END),1) avg_s "
                           "FROM agent_runs GROUP BY agent_id, model ORDER BY cost DESC"),
        "site_logs": q("SELECT id, site_id, tick, source, entries_json, simulated FROM site_logs ORDER BY id DESC "
                       "LIMIT 5"),
        "stand": core.kv_get("stand_summary"),
        "drill": drill,
        "gateway": gateway_clearance(),
    }


def gateway_clearance(assembly_id: str | None = None) -> dict:
    """What the team controller would read before launch_transit (see patches/). Never sends anything itself."""
    sql = "SELECT * FROM gonogo_polls WHERE status IN ('GO_FOR_LAUNCH','DEFAULT_GO')"
    args: tuple = ()
    if assembly_id:
        sql += " AND assembly_id=?"
        args = (assembly_id,)
    p = q1(sql + " ORDER BY id DESC LIMIT 1", args)
    kill = swarm().llm().kill
    if not p or kill:
        return {"clear": False, "reason": "kill switch on" if kill else "no GO poll", "poll": None}
    age = time.time() - (p["flight_at"] or 0)
    return {"clear": age < 1800, "reason": "GO by FLIGHT" if age < 1800 else "GO expired (>30 min)", "poll": p["id"],
            "azimuth": p["azimuth"], "destination": p["destination"], "flight_by": p["flight_by"]}


INDEX = HERE / "static" / "index.html"


class H(BaseHTTPRequestHandler):
    server_version = "ops-console/1"

    def log_message(self, *a):
        pass

    def _send(self, code, obj, ctype="application/json"):
        data = obj if isinstance(obj, (bytes, bytearray)) else json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(data)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("content-length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        parts = [x for x in u.path.split("/") if x]
        try:
            if u.path == "/":
                return self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/health":
                return self._send(200, {"ok": True, "loop": STATE["loop"], "tick": (STATE["snap"] or {}).get("tick")})
            if u.path == "/api/overview":
                return self._send(200, overview())
            if parts[:2] == ["api", "polls"] and len(parts) == 3:
                p = get_poll(int(parts[2]))
                return self._send(200 if p else 404, p or {"error": "no such poll"})
            if u.path == "/api/polls":
                return self._send(200, [get_poll(p["id"]) for p in q("SELECT id FROM gonogo_polls ORDER BY id DESC")])
            if u.path == "/api/agents":
                return self._send(200, overview()["agents"])
            if u.path == "/api/sites":
                return self._send(200, q("SELECT * FROM sites"))
            if u.path == "/api/tickets":
                return self._send(200, q("SELECT * FROM tickets ORDER BY id DESC LIMIT 200"))
            if u.path == "/api/rules":
                return self._send(200, q("SELECT * FROM flight_rules ORDER BY rule_key, version"))
            if u.path == "/api/gateway/clearance":
                a = parse_qs(u.query).get("assembly_id", [None])[0]
                return self._send(200, gateway_clearance(a))
            if u.path == "/api/controller-rules":
                return self._send(200, core.controller_rules())
            if parts[:2] == ["api", "drills"] and len(parts) == 3:
                return self._send(200, [dict(s, data=json.loads(s.pop("json"))) for s in q(
                    "SELECT step, at, phase, json FROM drill_steps WHERE drill_id=? ORDER BY step", (parts[2],))])
            if parts[:2] == ["api", "programs"] and len(parts) == 3:
                s = q1("SELECT * FROM sites WHERE id=?", (parts[2],))
                if not s:
                    return self._send(404, {"error": "no such site"})
                f = core.DATA / "programs" / f"{s['id'].replace(':', '_')}_v{s['program_version']}.py"
                return self._send(200, f.read_bytes(), "text/plain; charset=utf-8")
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": repr(e)[:400]})

    def do_POST(self):
        u = urlparse(self.path)
        parts = [x for x in u.path.split("/") if x]
        try:
            b = self._body()
            sw = swarm()
            if u.path == "/api/polls":
                return self._send(201, open_poll(b, sync=bool(b.get("wait"))))
            if parts[:2] == ["api", "polls"] and len(parts) == 4 and parts[3] == "flight":
                code, out = flight_call(int(parts[2]), b)
                return self._send(code, out)
            if u.path == "/api/drills/blackout":
                if STATE["drill"] and STATE["drill"].get("running"):
                    return self._send(409, {"error": "drill already running", "id": STATE["drill"]["id"]})
                did = drill_blackout(float(b.get("step_s", 2.5)))
                return self._send(202, {"drill_id": did, "watch": f"/api/drills/{did}", "SIMULATED": True})
            if u.path == "/api/tickets":
                tid = file_ticket(b.get("subsystem", ""), b.get("severity", "info"), b["title"], b.get("payload"),
                                  b.get("site_id"), b.get("created_by", "human"))
                return self._send(201, {"id": tid, "owner": core.route(b.get("subsystem", ""), b.get("site_id"))})
            if parts[:2] == ["api", "tickets"] and len(parts) == 4 and parts[3] == "status":
                ex("UPDATE tickets SET status=?, resolution=?, updated_at=? WHERE id=?",
                   (b.get("status", "closed"), b.get("resolution"), time.time(), int(parts[2])))
                return self._send(200, {"ok": True})
            if u.path == "/api/rules":
                rid = core.propose_rule(b["rule_key"], b["title"], b.get("text", ""), b.get("onboard", {}),
                                        b.get("controller", {}), b.get("proposer", "human"))
                return self._send(201, {"id": rid})
            if parts[:2] == ["api", "rules"] and len(parts) == 4:
                if not b.get("name"):
                    return self._send(400, {"error": "name required"})
                core.decide_rule(int(parts[2]), parts[3], b["name"])
                sw.log_decision("RULE", b["name"], f"rule #{parts[2]} {parts[3]}")
                return self._send(200, {"ok": True})
            if parts[:2] == ["api", "proposals"] and len(parts) == 4:
                if not b.get("name"):
                    return self._send(400, {"error": "name required"})
                p = q1("SELECT * FROM proposals WHERE id=?", (int(parts[2]),))
                if not p or p["status"] != "pending_human":
                    return self._send(409, {"error": "not pending"})
                st = "approved_human" if parts[3] == "approve" else "rejected_human"
                ex("UPDATE proposals SET status=?, decided_by=?, decided_at=? WHERE id=?", (st, b["name"], time.time(),
                                                                                           p["id"]))
                if st == "approved_human" and p["kind"] == "budget":
                    br = json.loads(p["payload_json"])
                    ex("UPDATE sites SET budget_cash=? WHERE id=?", (float(br["cash_usd"]), br["site_id"]))
                    ex("INSERT INTO budgets(created_at,tick,site_id,kind,amount,reason,actor) VALUES(?,?,?,?,?,?,?)",
                       (time.time(), None, br["site_id"], "cash", float(br["cash_usd"]), br.get("reason"), b["name"]))
                sw.log_decision("PROPOSAL", b["name"], f"proposal #{p['id']} {st}")
                return self._send(200, {"ok": True})
            if u.path == "/api/treasury/run":
                return self._send(200, core.treasury_run(STATE["snap"] or core.snapshot(), force=True))
            if u.path == "/api/kill":
                sw.llm().kill = bool(b.get("on", True))
                sw.log_decision("KILL", b.get("name", "api"), f"kill switch {'ON' if sw.llm().kill else 'OFF'}")
                return self._send(200, sw.llm().status())
            if parts[:2] == ["api", "agents"] and len(parts) == 4 and parts[3] == "wake":
                a = q1("SELECT * FROM agents WHERE id=?", (parts[2],))
                if not a or a["kind"] != "llm":
                    return self._send(404, {"error": "no such llm agent"})
                sw.wake(a, "manual wake", STATE["snap"] or core.snapshot())
                return self._send(202, {"ok": True})
            return self._send(404, {"error": "not found"})
        except KeyError as e:
            return self._send(400, {"error": f"missing {e}"})
        except Exception as e:
            return self._send(500, {"error": repr(e)[:400]})


def boot():
    core.init_db()
    sw = swarm()
    sw.ensure_proposals()
    sw.log_decision("BOOT", "ops-console", "service start")
    ensure_poll_cols()
    core.seed_rules()
    sw.ensure_roster()
    ex("UPDATE agents SET state='idle' WHERE state='running'")
    ex("UPDATE agent_runs SET ended=?, error='interrupted (service restart)' WHERE ended IS NULL", (time.time(),))
    # stand results (paid runs already made) -> kv for BACKROOM + UI
    stand = []
    for f in sorted((core.DATA / "stand").glob("stand_*.json")):
        d = json.loads(f.read_text())
        r = d.get("response") or {}
        stand.append({"file": f.name, "scenario": d.get("scenario"), "http": d.get("http"),
                      "fee": r.get("fee_charged_usd"), "survived": r.get("survived"), "ok": r.get("ok"),
                      "final_health": r.get("final_health"), "vm_fault": r.get("vm_fault"),
                      "status_now": "found by the real stand; reproduced in the strict twin; template fixed (v2)"})
    core.kv_set("stand_summary", stand)


def serve():
    boot()
    threading.Thread(target=rules_loop, name="rules-loop", daemon=True).start()
    srv = ThreadingHTTPServer((HOST, PORT), H)
    srv.daemon_threads = True
    print(f"ops-console on http://{HOST}:{PORT}", flush=True)
    srv.serve_forever()


# ---------------------------------------------------------------- selftest (offline)
def selftest() -> int:
    tmp = tempfile.mkdtemp(prefix="opsc-")
    core.DB_PATH = Path(tmp) / "t.db"
    os.environ["OPS_LLM"] = "0"
    ok = True

    def check(name, cond, extra=""):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""))

    import twin
    check("onboard twin selftest (strict VM semantics, 9 scenarios + plan expiry)", twin.selftest())
    boot()
    sw = swarm()
    check("roster seeded", len(q("SELECT id FROM agents")) >= 11, [a["id"] for a in q("SELECT id FROM agents")])
    check("rules seeded", len(q("SELECT id FROM flight_rules WHERE status='approved'")) == 6)
    # fake snapshot: no off-Earth sites, dry starter, healthy stream
    snap = {"ok": True, "tick": 700, "pulse": {"cash": 3.96e6, "home_spaceport_id": "earth_tanegashima",
                                               "wx_clearance": "clear", "wx_wind_shear_ms": 7.0},
            "ingestor_health": {"connected": True, "seq_lag": 0, "last_packet_age_s": 1.0},
            "whoami": {"reached_orbit": False}, "assemblies": [
                {"assembly_id": "asm_starter_lifter_1", "node_id": "earth_tanegashima", "link_tier": "high_gain_pass",
                 "health": 1.0, "battery_kwh": 60.0, "fuel_t": 0.0, "tick": 700}], "flights": []}
    core._cat_cache.update(t=time.time() + 1e6, d={
        "earth_spaceports": [{"id": "earth_tanegashima", "lat_deg": 30.4, "min_azimuth_deg": 45.0,
                              "max_azimuth_deg": 165.0, "propellant_cost_mult": 0.95}],
        "nodes": [{"id": "leo_return", "orbital_elements": {"a": 6778.0, "inc_deg": 51.64, "parent": "earth"},
                   "state_vector": {"light_time_s": 0.0226}},
                  {"id": "shackleton_rim", "state_vector": {"light_time_s": 1.33}}],
        "spot_prices_by_hub": {"earth": {"lox": 140.4, "lch4": 330.0, "lh2": 616.0}}})
    STATE["snap"] = snap
    poll = {"id": 0, "site": "earth_tanegashima", "assembly_id": "asm_starter_lifter_1", "destination": "leo_return",
            "azimuth": None, "payload_t": 0}
    v, r, ev = core.vote_fido(snap, poll)
    check("FIDO solves azimuth in corridor for leo_return", v == "GO" and 45 <= ev["azimuth"] <= 50, r)
    v, r, _ = core.vote_eecom(snap, poll)
    check("EECOM NO_GO on dry tanks", v == "NO_GO", r)
    v, r, _ = core.vote_inco(snap, poll)
    check("INCO GO on healthy stream", v == "GO", r)
    v, r, _ = core.vote_planner(snap, poll)
    check("Planner GO with reserve", v == "GO", r)
    p = open_poll({"azimuth": 46.0, "requested_by": "selftest"}, sync=True)
    check("poll: 5 votes + council, blocked by EECOM", len(p["votes"]) == 5 and p["status"] == "BLOCKED" and
          p["council"], [(x["console"], x["vote"], x["source"]) for x in p["votes"]])
    code, _ = flight_call(p["id"], {"decision": "GO", "name": "tester"})
    check("FLIGHT GO refused while NO_GO present", code == 409)
    code, out = flight_call(p["id"], {"decision": "SCRUB", "name": "tester"})
    check("FLIGHT SCRUB recorded with name", code == 200 and out["flight_by"] == "tester")
    # site spawn / contact / retire
    snap2 = dict(snap, assemblies=snap["assemblies"] + [
        {"assembly_id": "asm_rig_1", "node_id": "shackleton_rim", "link_tier": "high_gain_pass", "health": 0.99,
         "battery_kwh": 400, "fuel_t": 3, "power_ratio": 0.9, "tick": 700, "alive": 1}])
    core.sync_sites(snap2, spawn_cb=lambda s, a: sw.spawn_site_lead(s, a), retire_cb=sw.retire_site_lead)
    s = q1("SELECT * FROM sites WHERE id='asm_rig_1'")
    check("site created at L1 with program v1 + Site Lead agent", s and s["authority_level"] == 1 and
          s["program_version"] == 1 and q1("SELECT id FROM agents WHERE id='SITE_LEAD:asm_rig_1'"))
    check("EECOM brownout ticket from power_ratio", q1("SELECT id FROM tickets WHERE owner='EECOM' AND title LIKE "
                                                       "'%power_ratio%'"))
    snap3 = dict(snap2, tick=705, assemblies=[dict(snap2["assemblies"][1], link_tier="occluded_blackout", tick=705)])
    core.sync_sites(snap3)
    check("contact lost -> L0", q1("SELECT authority_level a FROM sites WHERE id='asm_rig_1'")["a"] == 0)
    snap4 = dict(snap2, tick=710, assemblies=[dict(snap2["assemblies"][1], link_tier="high_gain_pass", tick=710)])
    core.sync_sites(snap4)
    check("contact back -> L1 + site_log saved", q1("SELECT authority_level a FROM sites WHERE id='asm_rig_1'")["a"]
          == 1 and q1("SELECT id FROM site_logs WHERE site_id='asm_rig_1'"))
    snap5 = dict(snap2, tick=720, assemblies=[dict(snap2["assemblies"][1], alive=0, health=0.0, tick=720)])
    core.sync_sites(snap5, retire_cb=sw.retire_site_lead)
    check("wrecked -> site + Site Lead retired", q1("SELECT status FROM sites WHERE id='asm_rig_1'")["status"] ==
          "retired" and q1("SELECT state FROM agents WHERE id='SITE_LEAD:asm_rig_1'")["state"] == "retired")
    check("unowned subsystem routes to PLANNER", core.route("zzz", None) == "PLANNER")
    rid = core.propose_rule("FR-INCO-COMMSLOSS", "N=4", "longer", {"comms_loss_ticks": 4}, {}, "INCO")
    core.decide_rule(rid, "approve", "tester")
    check("rule versioning: v2 approved, v1 retired", core.approved_onboard_params().get("comms_loss_ticks") == 4 and
          q1("SELECT status FROM flight_rules WHERE rule_key='FR-INCO-COMMSLOSS' AND version=1")["status"] ==
          "retired")
    try:
        core.propose_rule("X", "bad", "", {"shed_order": ["warp_drive"]}, {}, "t")
        bad = False
    except Exception:
        bad = True
    check("bad onboard rule rejected by validator", bad)
    tr = core.treasury_run(snap, force=True)
    check("treasury ran (no active real sites -> reserve)", tr.get("sites") == 0, tr)
    out = sw.submit_proposals("EECOM", {"summary": "s", "tickets": [{"subsystem": "power", "severity": "info",
                                                                     "site_id": "", "title": "t1", "detail": "d"}],
                                        "close_ticket_ids": [], "rule_proposals": [],
                                        "budget_requests": [{"site_id": "x", "cash_usd": 9e9, "reason": "r"}]}, snap)
    check("agent proposals: ticket filed, oversized budget rejected by guardrail",
          any("ticket" in n for n in out) and q1("SELECT status FROM proposals WHERE kind='budget'")["status"] ==
          "rejected_guardrail", out)
    did = drill_blackout(step_s=0.0, wait_agents=False)
    for _ in range(100):
        if not STATE["drill"]["running"]:
            break
        time.sleep(0.1)
    steps = q("SELECT phase, json FROM drill_steps WHERE drill_id=? ORDER BY step", (did,))
    auths = [json.loads(s["json"]).get("authority") for s in steps]
    check("drill: L1 -> L0 -> L1 with log saved", "L0" in auths and auths[-1] == "L1" and
          q1("SELECT id FROM site_logs WHERE simulated=1"), [s["phase"] for s in steps])
    check("drill: EECOM + INCO tickets filed", q1("SELECT id FROM tickets WHERE simulated=1 AND owner='EECOM'") and
          q1("SELECT id FROM tickets WHERE simulated=1 AND owner='INCO'"))
    print("SELFTEST", "PASS" if ok else "FAIL", "db:", core.DB_PATH)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    serve()

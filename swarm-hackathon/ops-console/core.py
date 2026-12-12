"""ops-console core: own SQLite, read-only mission-control reader, deterministic consoles (WEATHER, FIDO/EECOM/INCO/
PLANNER evidence + rule votes, TREASURY, site sync with authority levels, EECOM/INCO monitors).

Never calls the match server. Match data comes only from mission-control's read-only POST /api/sql.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import sys
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
DB_PATH = Path(os.environ.get("OPS_DB", str(DATA / "ops.db")))
MC_URL = os.environ.get("OPS_MC_URL", "http://127.0.0.1:8200")
WX_URL = os.environ.get("OPS_WX_URL", "http://127.0.0.1:8420")
TEAM = Path("/root/swarm-hackathon/team-sample")
if str(TEAM) not in sys.path:
    sys.path.insert(0, str(TEAM))
sys.path.insert(0, str(HERE / "onboard"))

SEC_PER_TICK = 31_104          # 8.64 sim h
WLOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
  id TEXT PRIMARY KEY, assembly_id TEXT, label TEXT, node TEXT, status TEXT DEFAULT 'active',
  authority_level INTEGER DEFAULT 1, contact_state TEXT, link_tier TEXT, last_contact_tick INTEGER,
  next_pass_tick INTEGER, budget_cash REAL DEFAULT 0, budget_fuel REAL DEFAULT 0, program_version INTEGER DEFAULT 0,
  params_json TEXT, simulated INTEGER DEFAULT 0, created_tick INTEGER, retired_tick INTEGER, retire_reason TEXT,
  health REAL, battery_kwh REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS flight_rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT, rule_key TEXT, version INTEGER, status TEXT, title TEXT, text TEXT,
  proposer TEXT, approver TEXT, compiled_onboard_json TEXT, compiled_controller_json TEXT,
  created_at REAL, decided_at REAL);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, tick INTEGER, kind TEXT, subsystem TEXT, severity TEXT,
  site_id TEXT, owner TEXT, status TEXT DEFAULT 'open', title TEXT, payload_json TEXT, created_by TEXT,
  dedup_key TEXT UNIQUE, resolution TEXT, updated_at REAL, simulated INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS gonogo_polls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, tick INTEGER, kind TEXT, site TEXT, assembly_id TEXT,
  blueprint TEXT, azimuth REAL, destination TEXT, payload_t REAL, status TEXT, flight_decision TEXT, flight_by TEXT,
  flight_at REAL, flight_note TEXT, requested_by TEXT);
CREATE TABLE IF NOT EXISTS gonogo_votes (
  poll_id INTEGER, console TEXT, vote TEXT, reason TEXT, rule_vote TEXT, rule_reason TEXT, evidence_json TEXT,
  model TEXT, source TEXT, created_at REAL, PRIMARY KEY (poll_id, console));
CREATE TABLE IF NOT EXISTS budgets (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, tick INTEGER, site_id TEXT, kind TEXT, amount REAL,
  reason TEXT, actor TEXT);
CREATE TABLE IF NOT EXISTS site_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, site_id TEXT, tick INTEGER, saved_at REAL, source TEXT, entries_json TEXT,
  simulated INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY, role TEXT, title TEXT, kind TEXT, model TEXT, owned_json TEXT, prompt TEXT,
  state TEXT DEFAULT 'idle', site_id TEXT, heartbeat_s INTEGER, last_wake REAL, last_seen_ticket INTEGER DEFAULT 0,
  last_action TEXT, last_summary TEXT, runs INTEGER DEFAULT 0, tokens_in INTEGER DEFAULT 0,
  tokens_out INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0, created_at REAL, retired_at REAL, simulated INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS agent_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, agent_id TEXT, trigger TEXT, model TEXT, started REAL, ended REAL, ok INTEGER,
  input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL, output_json TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS drill_steps (
  drill_id TEXT, step INTEGER, at REAL, phase TEXT, json TEXT, PRIMARY KEY (drill_id, step));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT, updated_at REAL);
"""

_local = threading.local()


def db() -> sqlite3.Connection:
    c = getattr(_local, "conn", None)
    if c is None or getattr(_local, "path", None) != str(DB_PATH):
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(DB_PATH), timeout=15, check_same_thread=False, isolation_level=None)  # autocommit
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=15000")
        _local.conn, _local.path = c, str(DB_PATH)
    return c


def init_db():
    with WLOCK:
        db().executescript(SCHEMA)
        db().commit()


def q(sql, args=()):
    return [dict(r) for r in db().execute(sql, args).fetchall()]


def q1(sql, args=()):
    r = db().execute(sql, args).fetchone()
    return dict(r) if r else None


def ex(sql, args=()):
    with WLOCK:
        c = db()
        try:
            cur = c.execute(sql, args)
        except Exception:
            if c.in_transaction:
                c.rollback()
            raise
        return cur.lastrowid


def kv_get(k, default=None):
    r = q1("SELECT v FROM kv WHERE k=?", (k,))
    return json.loads(r["v"]) if r else default


def kv_set(k, v):
    ex("INSERT INTO kv(k,v,updated_at) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v, "
       "updated_at=excluded.updated_at", (k, json.dumps(v), time.time()))


# ---------------------------------------------------------------- mission-control (read-only)
def mc_sql(sql: str, params=None, limit: int = 500) -> list[dict]:
    body = json.dumps({"sql": sql, "params": params or [], "limit": limit}).encode()
    req = urllib.request.Request(MC_URL + "/api/sql", data=body, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        d = json.loads(r.read())
    return [dict(zip(d["columns"], row)) for row in d["rows"]]


def http_json(url: str, timeout: float = 4.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


_cat_cache: dict = {}


def catalog() -> dict:
    if _cat_cache.get("t", 0) > time.time() - 600:
        return _cat_cache["d"]
    rows = mc_sql("SELECT body_json FROM catalog", limit=1)
    d = json.loads(rows[0]["body_json"]) if rows else {}
    _cat_cache.update(t=time.time(), d=d)
    return d


def snapshot() -> dict:
    """One read of the live match state (via mission-control)."""
    s: dict = {"ok": True, "at": time.time()}
    try:
        s["tick"] = mc_sql("SELECT tick, stream_epoch FROM v_now")[0]["tick"]
        p = mc_sql("SELECT * FROM telemetry_pulses ORDER BY tick DESC, seq DESC LIMIT 1")
        s["pulse"] = p[0] if p else {}
        kv = {r["key"]: r["value_json"] for r in mc_sql("SELECT key, value_json FROM kv")}
        for k in ("server_health", "ingestor_health", "whoami", "event_info", "last_hello"):
            try:
                s[k] = json.loads(kv.get(k) or "null")
            except Exception:
                s[k] = None
        s["assemblies"] = mc_sql(
            "SELECT a.* FROM assembly_vitals a JOIN (SELECT assembly_id, MAX(tick) mt FROM assembly_vitals "
            "GROUP BY assembly_id) m ON a.assembly_id=m.assembly_id AND a.tick=m.mt")
        f = mc_sql("SELECT tick, assembly_id, phase, outcome, to_node FROM flights ORDER BY tick DESC LIMIT 5")
        s["flights"] = f
    except Exception as e:
        s["ok"] = False
        s["error"] = repr(e)[:300]
    return s


def is_earth_node(node: str | None) -> bool:
    return (node or "").startswith("earth") or node in (None, "", "earth")


def node_info(node_id: str) -> dict:
    for n in catalog().get("nodes", []):
        if n.get("id") == node_id:
            return n
    return {}


def spaceport(sp_id: str) -> dict:
    for sp in catalog().get("earth_spaceports", []):
        if sp.get("id") == sp_id:
            return sp
    return {}


def light_lag_ticks(node_id: str) -> tuple[float, int]:
    lt = float((node_info(node_id).get("state_vector") or {}).get("light_time_s") or 0.0)
    return lt, int(math.ceil(2 * lt / SEC_PER_TICK)) if lt > 0 else 0


# ---------------------------------------------------------------- tickets
SUBSYSTEM_OWNER = {
    "weather": "WEATHER", "launch_window": "FIDO", "trajectory": "FIDO", "azimuth": "FIDO",
    "power": "EECOM", "thermal": "EECOM", "consumables": "EECOM", "fuel": "EECOM", "brownout": "EECOM",
    "comms": "INCO", "blackout": "INCO", "uplink": "INCO", "light_delay": "INCO", "dsn": "INCO",
    "onboard_code": "BACKROOM", "flight_software": "BACKROOM", "vm_fault": "BACKROOM",
    "market": "COMMERCE", "contracts": "COMMERCE", "diplomacy": "COMMERCE", "pr": "COMMERCE",
    "budget": "TREASURY", "treasury": "TREASURY", "strategy": "PLANNER",
}


def route(subsystem: str, site_id: str | None) -> str:
    sub = (subsystem or "").lower()
    if sub in ("site_ops", "site") and site_id:
        a = q1("SELECT id FROM agents WHERE site_id=? AND state!='retired' AND role='site_lead'", (site_id,))
        if a:
            return a["id"]
    owner = SUBSYSTEM_OWNER.get(sub)
    return owner or "PLANNER"        # unrecognised -> Planner


def file_ticket(subsystem, severity, title, payload=None, site_id=None, created_by="system", owner=None,
                dedup=None, tick=None, simulated=0, kind="ticket") -> int | None:
    owner = owner or route(subsystem, site_id)
    dkey = dedup or hashlib.sha1(f"{owner}|{title}".encode()).hexdigest()
    try:
        return ex("INSERT INTO tickets(created_at,tick,kind,subsystem,severity,site_id,owner,status,title,payload_json,"
                  "created_by,dedup_key,updated_at,simulated) VALUES(?,?,?,?,?,?,?,'open',?,?,?,?,?,?)",
                  (time.time(), tick, kind, subsystem, severity, site_id, owner, title,
                   json.dumps(payload or {}), created_by, dkey, time.time(), simulated))
    except sqlite3.IntegrityError:
        return None


# ---------------------------------------------------------------- flight rules
SEED_RULES = [
    ("FR-GONOGO-ANY", "Any single NO_GO blocks a launch/transfer",
     "WEATHER, FIDO, EECOM, INCO and PLANNER vote; any NO_GO blocks; FLIGHT (human) makes the final call.",
     {}, {"require_poll": True, "any_nogo_blocks": True}),
    ("FR-EECOM-SHED", "Brownout shed order (EECOM)",
     "Cut loads in this order as battery falls: industry, dust_sweep, bakeout, repair, cryocooler, heater "
     "(heater only down to freeze protection).",
     {"shed_order": ["industry", "dust_sweep", "bakeout", "repair", "cryocooler", "heater"],
      "shed_batt": [0.45, 0.35, 0.28, 0.22, 0.16, 0.10], "night_pre_shed_batt": 0.70}, {}),
    ("FR-INCO-COMMSLOSS", "Hold last safe plan after N ticks without contact (INCO)",
     "Onboard holds the last uploaded plan at hold_duty once contact is lost for comms_loss_ticks ticks. "
     "Uplinks must land at least 1 tick (plus round-trip light lag) before a predicted blackout.",
     {"comms_loss_ticks": 3, "hold_duty": 0.5}, {"uplink_margin_ticks": 1}),
    ("FR-FLARE-SAFE", "Solar flare / CME safe mode",
     "When flare_active or cme_eta_ticks <= 2, cap duty at 0.15 and scrub EDAC.",
     {"cme_lead_ticks": 2.0, "flare_duty": 0.15}, {}),
    ("FR-TREASURY", "Site budgets", "Every 60 ticks keep max($1M, 25% cash) in reserve; split the rest across "
     "active sites (cap $500k each). The controller refuses site spends above the site budget.",
     {}, {"reserve_min_usd": 1_000_000, "reserve_frac": 0.25, "site_cap_usd": 500_000, "every_ticks": 60}),
    ("FR-LAUNCH-WX", "Weather launch criteria", "Launch only on weather-watch verdict GO (clearance clear, shear "
     "below the learned caution threshold, no rise projected).", {}, {"weather_verdict": "GO"}),
]


def seed_rules():
    if q1("SELECT id FROM flight_rules LIMIT 1"):
        return
    for key, title, text, onb, ctl in SEED_RULES:
        ex("INSERT INTO flight_rules(rule_key,version,status,title,text,proposer,approver,compiled_onboard_json,"
           "compiled_controller_json,created_at,decided_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
           (key, 1, "approved", title, text, "ops-console seed", "seed (re-approve as FLIGHT)", json.dumps(onb),
            json.dumps(ctl), time.time(), time.time()))


def approved_onboard_params() -> dict:
    p: dict = {}
    for r in q("SELECT * FROM flight_rules WHERE status='approved' ORDER BY rule_key, version"):
        p.update(json.loads(r["compiled_onboard_json"] or "{}"))
    return p


def controller_rules() -> dict:
    p: dict = {}
    for r in q("SELECT * FROM flight_rules WHERE status='approved' ORDER BY rule_key, version"):
        p.update(json.loads(r["compiled_controller_json"] or "{}"))
    return p


def propose_rule(rule_key, title, text, onboard: dict, controller: dict, proposer: str) -> int:
    import gen
    if onboard:
        gen.merge_params(onboard)      # validates keys/shape; raises on bad input
        bad = [k for k in onboard if k not in gen.DEFAULT_PARAMS or k in ("ver", "site", "log_cap", "plan")]
        if bad:
            raise ValueError(f"onboard keys not allowed in a rule: {bad}")
    v = (q1("SELECT MAX(version) v FROM flight_rules WHERE rule_key=?", (rule_key,)) or {}).get("v") or 0
    return ex("INSERT INTO flight_rules(rule_key,version,status,title,text,proposer,compiled_onboard_json,"
              "compiled_controller_json,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
              (rule_key, v + 1, "proposed", title, text, proposer, json.dumps(onboard), json.dumps(controller),
               time.time()))


def decide_rule(rule_id: int, decision: str, who: str):
    r = q1("SELECT * FROM flight_rules WHERE id=?", (rule_id,))
    if not r:
        raise KeyError("no such rule")
    if decision == "approve":
        ex("UPDATE flight_rules SET status='retired' WHERE rule_key=? AND status='approved' AND id!=?",
           (r["rule_key"], rule_id))
        ex("UPDATE flight_rules SET status='approved', approver=?, decided_at=? WHERE id=?", (who, time.time(), rule_id))
    elif decision in ("reject", "retire"):
        ex("UPDATE flight_rules SET status=?, approver=?, decided_at=? WHERE id=?",
           ("retired" if decision == "retire" else "rejected", who, time.time(), rule_id))
    else:
        raise ValueError("decision must be approve|reject|retire")


# ---------------------------------------------------------------- deterministic console evidence + rule votes
def wx_status() -> dict:
    try:
        d = http_json(WX_URL + "/api/status")
        return {"source": "weather-watch :8420", "verdict": d.get("verdict"), "reasons": d.get("reasons"),
                "stale": d.get("stale"), "tick": d.get("tick"), "est_go_tick": d.get("est_go_tick"),
                "weather": d.get("weather")}
    except Exception as e:
        return {"source": "fallback telemetry_pulses wx_* (weather-watch unreachable: %s)" % repr(e)[:80]}


def vote_weather(snap: dict, poll: dict) -> tuple[str, str, dict]:
    w = wx_status()
    if w.get("verdict"):
        v = "GO" if w["verdict"] == "GO" and not w.get("stale") else "NO_GO"
        return v, f"weather-watch {w['verdict']}: " + "; ".join(w.get("reasons") or [])[:200], w
    p = snap.get("pulse") or {}
    clr, shear = p.get("wx_clearance"), p.get("wx_wind_shear_ms")
    w.update(clearance=clr, shear=shear)
    v = "GO" if clr == "clear" and (shear or 99) < 21.6 else "NO_GO"
    return v, f"fallback: clearance {clr}, shear {shear} m/s", w


def fido_evidence(snap: dict, poll: dict) -> dict:
    from astro.azimuth import solve_corridor   # team-sample, read-only
    sp_id = poll.get("site") or (snap.get("pulse") or {}).get("home_spaceport_id") or "earth_tanegashima"
    sp = spaceport(sp_id)
    dest = poll.get("destination") or "leo_return"
    el = node_info(dest).get("orbital_elements") or {}
    inc = el.get("inc_deg")
    ev = {"spaceport": sp_id, "corridor": [sp.get("min_azimuth_deg"), sp.get("max_azimuth_deg")],
          "lat_deg": sp.get("lat_deg"), "destination": dest, "target_inc_deg": inc}
    if not sp:
        ev["error"] = "spaceport not in catalog"
        return ev
    if inc is not None and el.get("parent") == "earth":
        v_orb = math.sqrt(398600.4418 / float(el.get("a") or 6778.0)) * 1000.0
        sol = solve_corridor(sp, float(inc), v_orb)
        ev["solver"] = sol
    az = poll.get("azimuth")
    if az is None and ev.get("solver"):
        az = ev["solver"]["azimuth_deg"]
    ev["azimuth"] = az
    if az is not None:
        lat = math.radians(sp["lat_deg"])
        inc_ach = math.degrees(math.acos(max(-1, min(1, math.cos(lat) * math.sin(math.radians(az))))))
        ev["inc_achieved_deg"] = round(inc_ach, 2)
        if inc is not None:
            v_orb = math.sqrt(398600.4418 / float(el.get("a") or 6778.0)) * 1000.0
            ev["dv_plane_ms"] = round(2 * v_orb * math.sin(math.radians(abs(inc_ach - inc)) / 2), 1)
        ev["in_corridor"] = sp["min_azimuth_deg"] <= az <= sp["max_azimuth_deg"]
    return ev


def vote_fido(snap, poll):
    ev = fido_evidence(snap, poll)
    if ev.get("error") or ev.get("azimuth") is None:
        return "NO_GO", f"no azimuth solution ({ev.get('error', 'no target inclination')})", ev
    if not ev["in_corridor"]:
        return "NO_GO", f"azimuth {ev['azimuth']} outside corridor {ev['corridor']} (server rejects with 400)", ev
    dv = ev.get("dv_plane_ms")
    if dv is not None and dv > 250:
        return "NO_GO", f"az {ev['azimuth']} gives inc {ev['inc_achieved_deg']} vs target {ev['target_inc_deg']}: " \
                        f"plane change {dv} m/s > 250", ev
    return "GO", f"az {ev['azimuth']} in corridor {ev['corridor']}; inc {ev.get('inc_achieved_deg')} vs " \
                 f"{ev.get('target_inc_deg')} target, plane change {dv} m/s", ev


STARTER_LOAD_T = {"lox": 415.0, "lch4": 91.0, "lh2": 16.0}


def eecom_evidence(snap, poll):
    asm_id = poll.get("assembly_id") or "asm_starter_lifter_1"
    a = next((x for x in snap.get("assemblies") or [] if x["assembly_id"] == asm_id), None)
    return {"assembly_id": asm_id, "vitals": a, "starter_full_load_t": STARTER_LOAD_T}


def vote_eecom(snap, poll):
    ev = eecom_evidence(snap, poll)
    a = ev["vitals"]
    if not a:
        return "NO_GO", f"no vitals for {ev['assembly_id']} in mission-control", ev
    fuel = a.get("fuel_t")
    if fuel is not None and fuel < 1.0:
        return "NO_GO", f"{ev['assembly_id']} tanks dry (fuel_t {fuel}); buy+load ~415 t LOX / 91 t LCH4 / 16 t LH2 " \
                        f"first", ev
    if (a.get("health") or 0) < 0.9 or a.get("has_fault"):
        return "NO_GO", f"health {a.get('health')} fault {a.get('has_fault')}", ev
    return "GO", f"fuel {fuel} t, health {a.get('health')}, battery {a.get('battery_kwh')} kWh, no fault", ev


def inco_evidence(snap, poll):
    ih = snap.get("ingestor_health") or {}
    asm_id = poll.get("assembly_id") or "asm_starter_lifter_1"
    a = next((x for x in snap.get("assemblies") or [] if x["assembly_id"] == asm_id), None) or {}
    dest = poll.get("destination") or "leo_return"
    lt, lag = light_lag_ticks(dest)
    return {"ingestor": {k: ih.get(k) for k in ("state", "connected", "seq_lag", "last_packet_age_s",
                                                 "unrecoverable_gaps")},
            "link_tier": a.get("link_tier"), "dest": dest, "light_time_s": round(lt, 4),
            "round_trip_lag_ticks": lag, "retention_window_ticks": (snap.get("event_info") or {}).get(
                "retention_window_ticks")}


def vote_inco(snap, poll):
    ev = inco_evidence(snap, poll)
    ih = ev["ingestor"]
    if not ih.get("connected") or (ih.get("seq_lag") or 0) > 5 or (ih.get("last_packet_age_s") or 99) > 30:
        return "NO_GO", f"stream not healthy (connected {ih.get('connected')}, lag {ih.get('seq_lag')}, age " \
                        f"{ih.get('last_packet_age_s')} s): flight_playback would be lost after the " \
                        f"{ev.get('retention_window_ticks')}-tick ring buffer", ev
    if ev["link_tier"] not in ("high_gain_pass", None):
        return "NO_GO", f"pad link {ev['link_tier']}: commands would queue", ev
    return "GO", f"stream live (lag {ih.get('seq_lag')}), pad link {ev['link_tier']}, {ev['dest']} light time " \
                 f"{ev['light_time_s']} s = {ev['round_trip_lag_ticks']} tick round trip", ev


def propellant_cost_usd(sp_id: str) -> float:
    prices = (catalog().get("spot_prices_by_hub") or {}).get("earth") or {}
    mult = float(spaceport(sp_id).get("propellant_cost_mult") or 1.0)
    return sum(t * float(prices.get(c, 0)) * 1.07 * mult for c, t in STARTER_LOAD_T.items())


def planner_evidence(snap, poll):
    who = snap.get("whoami") or {}
    cash = float((snap.get("pulse") or {}).get("cash") or who.get("cash_usd") or 0)
    sp_id = poll.get("site") or who.get("home_spaceport_id") or "earth_tanegashima"
    rules = controller_rules()
    reserve = max(rules.get("reserve_min_usd", 1_000_000), rules.get("reserve_frac", 0.25) * cash)
    return {"cash_usd": round(cash), "propellant_cost_usd": round(propellant_cost_usd(sp_id)),
            "reserve_usd": round(reserve), "reached_orbit": who.get("reached_orbit"),
            "blueprint": poll.get("blueprint"), "starter_is_free": True, "payload_t": poll.get("payload_t"),
            "flights_so_far": len(snap.get("flights") or [])}


def vote_planner(snap, poll):
    ev = planner_evidence(snap, poll)
    after = ev["cash_usd"] - ev["propellant_cost_usd"]
    if after < ev["reserve_usd"]:
        return "NO_GO", f"cash after propellant ${after:,.0f} below reserve ${ev['reserve_usd']:,.0f}", ev
    why = "first orbit unlocks off-Earth play" if not ev.get("reached_orbit") else "fleet growth"
    return "GO", f"cash ${ev['cash_usd']:,.0f}, propellant ~${ev['propellant_cost_usd']:,.0f}, reserve kept " \
                 f"${ev['reserve_usd']:,.0f}; {why}", ev


RULE_VOTERS = {"WEATHER": vote_weather, "FIDO": vote_fido, "EECOM": vote_eecom, "INCO": vote_inco,
               "PLANNER": vote_planner}


# ---------------------------------------------------------------- treasury (rule-based)
def treasury_run(snap: dict, actor="TREASURY", force=False) -> dict:
    rules = controller_rules()
    tick = snap.get("tick") or 0
    last = kv_get("treasury_last_tick", -10**9)
    every = int(rules.get("every_ticks", 60))
    if not force and tick - last < every:
        return {"skipped": True, "next_tick": last + every}
    cash = float((snap.get("pulse") or {}).get("cash") or 0)
    reserve = max(rules.get("reserve_min_usd", 1_000_000), rules.get("reserve_frac", 0.25) * cash)
    sites = q("SELECT * FROM sites WHERE status='active' AND simulated=0")
    alloc = max(0.0, cash - reserve)
    per = min(rules.get("site_cap_usd", 500_000), alloc / len(sites)) if sites else 0.0
    out = {"tick": tick, "cash": round(cash), "reserve": round(reserve), "sites": len(sites), "per_site": round(per)}
    if not sites:
        ex("INSERT INTO budgets(created_at,tick,site_id,kind,amount,reason,actor) VALUES(?,?,?,?,?,?,?)",
           (time.time(), tick, "RESERVE", "cash", round(cash), "no active off-Earth sites: all cash held by Planner "
            "reserve", actor))
    for s in sites:
        fuel = float(s.get("budget_fuel") or 0)
        ex("UPDATE sites SET budget_cash=? WHERE id=?", (per, s["id"]))
        ex("INSERT INTO budgets(created_at,tick,site_id,kind,amount,reason,actor) VALUES(?,?,?,?,?,?,?)",
           (time.time(), tick, s["id"], "cash", per, f"equal split of ${alloc:,.0f} above reserve", actor))
        ex("INSERT INTO budgets(created_at,tick,site_id,kind,amount,reason,actor) VALUES(?,?,?,?,?,?,?)",
           (time.time(), tick, s["id"], "fuel", fuel, "fuel held at site (from vitals)", actor))
    kv_set("treasury_last_tick", tick)
    kv_set("treasury_last", out)
    return out


# ---------------------------------------------------------------- sites + authority + monitors
def contact_from_link(link: str | None, missing: bool) -> str:
    if missing:
        return "lost"
    return {"high_gain_pass": "contact", "low_rate_beacon": "beacon", "occluded_blackout": "lost"}.get(
        link or "", "unknown")


def set_contact(site: dict, contact: str, tick, simulated=0, log_entries=None) -> list[str]:
    """Authority transitions. Lost contact -> L0 automatically; on return the onboard log is saved and the site
    moves back up one level (L0 -> L1). Returns human-readable transitions."""
    out = []
    prev = site.get("contact_state")
    lvl = site.get("authority_level") if site.get("authority_level") is not None else 1
    if contact == "lost" and lvl > 0:
        ex("UPDATE sites SET authority_level=0, contact_state=?, updated_at=? WHERE id=?", (contact, time.time(),
                                                                                          site["id"]))
        file_ticket("comms", "warning", f"{site['id']}: contact lost, site dropped to L0 (onboard safety only)",
                    {"tick": tick, "link": contact}, site["id"], "INCO-rules", dedup=f"lost:{site['id']}:{tick}",
                    tick=tick, simulated=simulated)
        out.append(f"L{lvl}->L0 (contact lost)")
    elif contact in ("contact", "beacon") and prev == "lost":
        ex("INSERT INTO site_logs(site_id,tick,saved_at,source,entries_json,simulated) VALUES(?,?,?,?,?,?)",
           (site["id"], tick, time.time(), "onboard mem log downlink" if log_entries is not None else
            "vitals only (no onboard log channel on the live stream)", json.dumps(log_entries or []), simulated))
        new = min(1, lvl + 1)
        ex("UPDATE sites SET authority_level=?, contact_state=?, last_contact_tick=?, updated_at=? WHERE id=?",
           (new, contact, tick, time.time(), site["id"]))
        file_ticket("comms", "info", f"{site['id']}: contact restored, onboard log saved, back to L{new}",
                    {"tick": tick, "entries": len(log_entries or [])}, site["id"], "INCO-rules",
                    dedup=f"back:{site['id']}:{tick}", tick=tick, simulated=simulated)
        out.append(f"L{lvl}->L{new} (contact restored, log saved)")
    else:
        upd = "last_contact_tick=?," if contact == "contact" else ""
        args = ((tick,) if contact == "contact" else ()) + (contact, time.time(), site["id"])
        ex(f"UPDATE sites SET {upd} contact_state=?, updated_at=? WHERE id=?", args)
    return out


def build_site_program(site_id: str, version: int, extra: dict | None = None, simulated=False) -> dict:
    """Generate the per-site onboard program (template + approved rule params + budget). NOT uploaded:
    upload_site_autonomy is a game action; the controller/human does that."""
    import gen
    over = approved_onboard_params()
    over.update(extra or {})
    over.update({"site": site_id, "ver": version})
    src, p = gen.render(over)
    errs = gen.strict_lint(src)
    d = DATA / "programs"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{site_id.replace(':', '_')}_v{version}.py"
    path.write_text(src)
    ex("UPDATE sites SET program_version=?, params_json=? WHERE id=?", (version, json.dumps(p), site_id))
    return {"path": str(path), "lint_errors": errs, "params": p, "bytes": len(src.encode())}


def sync_sites(snap: dict, spawn_cb=None, retire_cb=None) -> list[str]:
    """Create a site (+ Site Lead agent via spawn_cb) for each off-Earth assembly; retire wrecked/vanished ones;
    derive contact from link_tier / next_pass_tick."""
    notes = []
    if not snap.get("ok"):
        return notes
    tick = snap.get("tick") or 0
    seen = set()
    for a in snap.get("assemblies") or []:
        if is_earth_node(a.get("node_id")) or a.get("in_transit"):
            continue
        sid = a["assembly_id"]
        seen.add(sid)
        site = q1("SELECT * FROM sites WHERE id=?", (sid,))
        if not site:
            ex("INSERT INTO sites(id,assembly_id,label,node,status,authority_level,contact_state,link_tier,"
               "last_contact_tick,next_pass_tick,created_tick,health,battery_kwh,updated_at) "
               "VALUES(?,?,?,?,'active',1,?,?,?,?,?,?,?,?)",
               (sid, sid, a.get("label"), a.get("node_id"), contact_from_link(a.get("link_tier"), False),
                a.get("link_tier"), a.get("tick"), a.get("next_pass_tick"), tick, a.get("health"),
                a.get("battery_kwh"), time.time()))
            build_site_program(sid, 1)
            notes.append(f"new site {sid} at {a.get('node_id')}")
            if spawn_cb:
                spawn_cb(sid, a)
            site = q1("SELECT * FROM sites WHERE id=?", (sid,))
        if site["status"] != "active":
            continue
        dead = (a.get("alive") == 0) or (a.get("health") is not None and a["health"] <= 0.0)
        if dead:
            ex("UPDATE sites SET status='retired', retired_tick=?, retire_reason='wrecked' WHERE id=?", (tick, sid))
            notes.append(f"site {sid} wrecked -> retired")
            if retire_cb:
                retire_cb(sid, "wrecked")
            continue
        ex("UPDATE sites SET link_tier=?, next_pass_tick=?, node=?, health=?, battery_kwh=? WHERE id=?",
           (a.get("link_tier"), a.get("next_pass_tick"), a.get("node_id"), a.get("health"), a.get("battery_kwh"),
            sid))
        missing = (tick - (a.get("tick") or tick)) > 16
        notes += set_contact(site, contact_from_link(a.get("link_tier"), missing), a.get("tick"))
        if (a.get("battery_kwh") is not None and a.get("power_ratio") is not None and a["power_ratio"] < 0.95):
            file_ticket("power", "warning", f"{sid}: power_ratio {a['power_ratio']:.2f} (brownout)", a, sid,
                        "EECOM-rules", dedup=f"pr:{sid}:{tick // 20}", tick=tick)
    ih = snap.get("ingestor_health") or {}
    for s in q("SELECT * FROM sites WHERE status='active' AND simulated=0"):
        if s["id"] not in seen and ih.get("connected") and (ih.get("seq_lag") or 0) < 5:
            gone = kv_get(f"gone:{s['id']}", tick)
            kv_set(f"gone:{s['id']}", gone)
            if tick - gone > 64:
                ex("UPDATE sites SET status='retired', retired_tick=?, retire_reason='vanished (sold/scrapped)' "
                   "WHERE id=?", (tick, s["id"]))
                notes.append(f"site {s['id']} vanished -> retired")
                if retire_cb:
                    retire_cb(s["id"], "vanished")
    return notes


def monitors(snap: dict) -> list[int]:
    """Deterministic EECOM / INCO / WEATHER rule monitors that file tickets (dedup'd)."""
    out = []
    if not snap.get("ok"):
        t = file_ticket("comms", "warning", "mission-control unreachable from ops-console", {"err": snap.get("error")},
                        created_by="INCO-rules", dedup=f"mc:{int(time.time() // 600)}")
        return [t] if t else []
    tick = snap.get("tick") or 0
    for a in snap.get("assemblies") or []:
        if a.get("fuel_t") is not None and a["fuel_t"] < 1.0 and is_earth_node(a.get("node_id")):
            out.append(file_ticket("fuel", "caution", f"{a['assembly_id']} tanks dry at {a.get('node_id')} "
                                   "(fuel_t 0): launch blocked until refuel", {"vitals": a}, None, "EECOM-rules",
                                   dedup=f"dry:{a['assembly_id']}", tick=tick))
    ih = snap.get("ingestor_health") or {}
    if ih and (not ih.get("connected") or (ih.get("seq_lag") or 0) > 10):
        out.append(file_ticket("comms", "warning", "ingestor lagging/disconnected: risk of losing packets beyond the "
                               "16-tick ring buffer", ih, None, "INCO-rules", dedup=f"ing:{tick // 30}", tick=tick))
    if ih.get("unrecoverable_gaps"):
        out.append(file_ticket("dsn", "info", f"ingestor reports {ih['unrecoverable_gaps']} unrecoverable stream gap(s) "
                               f"({ih.get('gap_seqs_unrecoverable')} seqs) since start", ih, None, "INCO-rules",
                               dedup=f"gaps:{ih.get('unrecoverable_gaps')}", tick=tick))
    w = wx_status()
    if w.get("verdict") in ("NO_GO", "HOLD"):
        out.append(file_ticket("weather", "caution", f"home pad weather {w['verdict']}", w, None, "WEATHER",
                               dedup=f"wx:{w['verdict']}:{tick // 20}", tick=tick))
    return [x for x in out if x]

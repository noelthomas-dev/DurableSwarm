#!/usr/bin/env python3
# rfp-watch: Market Analyst agent for the swarm (Swarm OS: agents read and PROPOSE only).
# Polls GET /v1/rfps ($0, not DSN-metered) and watches for new RFPs, open bid windows, bid-count changes,
# awards, and new consortiums. For each one it scores how well we fit, files an ops-console ticket, and
# optionally writes a short Claude brief (Haiku 5.5). It NEVER bids, signs, or sends any game action.
#
#   python3 rfp_watch.py             # run the service (127.0.0.1:8440)
#   python3 rfp_watch.py --once      # one poll, print alerts, exit
#   python3 rfp_watch.py --selftest  # offline fixture tests
import json, os, sqlite3, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = "/root/swarm-hackathon/.env"
DB = os.path.join(HERE, "data", "rfp_watch.db")
POLL_S = float(os.environ.get("RFP_POLL_S", "15"))
PORT = int(os.environ.get("RFP_PORT", "8440"))
OPS = os.environ.get("RFP_OPS_URL", "http://127.0.0.1:8430")
LLM = os.environ.get("RFP_LLM", "1") == "1"
MODEL = os.environ.get("RFP_MODEL", "claude-haiku-5-5")
LLM_MAX_PER_HOUR = 20

# What we can deliver today with tested hardware. Proven: Starter Lifter ascent 300/300 in sim + 7/7 real, to
# leo_return (az 46). Not proven: any off-Earth site survival (coolant/thermal), landing, reentry, deep space.
CAPABILITY = {
    "comms_coverage": ("MAYBE", "LEO relay sat at leo_return reachable (7/7 launches); onboard survival must pass the "
                                "coolant-leak + heat-loss twin and a $750 autonomy stand first"),
    "sustained_power": ("NO", "needs a powered site at the target (lunar landing / night survival): no tested hardware"),
    "body_survey": ("NO", "needs deep-space transit + survey payload: not built or simulated"),
    "commodity_delivery": ("NO", "needs mining/fab + an Earth reentry capsule: no reentry sim or heat shield"),
}
LEO_NODES = ("leo_return", "leo_freeflyer", "leo_equatorial")


def load_env():
    env = {}
    try:
        for line in open(ENV_FILE):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


def db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS rfps (id TEXT PRIMARY KEY, first_seen_tick INTEGER, last_seen_tick INTEGER,
        status TEXT, bid_count INTEGER, body_json TEXT);
    CREATE TABLE IF NOT EXISTS consortiums (id TEXT PRIMARY KEY, first_seen_tick INTEGER, body_json TEXT);
    CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER, at REAL, kind TEXT,
        rfp_id TEXT, fit TEXT, title TEXT, detail TEXT, brief TEXT, ticket_id INTEGER);
    CREATE TABLE IF NOT EXISTS state (k TEXT PRIMARY KEY, v TEXT);
    """)
    return c


def get_json(url, token=None, timeout=10):
    h = {"Accept": "application/json", "X-Spacerace-Source": "custom"}
    if token:
        h["Authorization"] = "Bearer " + token
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout))


def window(r, tick):
    rel = r.get("release_tick") or 0
    dl = r.get("bid_deadline_tick")
    if dl is None:
        return "unknown"
    if tick < rel:
        return "upcoming"
    return "open" if tick < dl else "closed"


def assess(r, tick):
    kind = r.get("kind") or "?"
    fit, why = CAPABILITY.get(kind, ("NO", "unknown RFP kind"))
    tgt = r.get("target_node") or ""
    if kind == "comms_coverage" and tgt and tgt not in LEO_NODES:
        fit, why = "NO", f"relay needed at {tgt}, beyond LEO: no tested transit"
    ceiling = float(r.get("payout") or r.get("ceiling_usd") or 0.0)
    bids = int(r.get("bid_count") or 0)
    ask = round(ceiling * (0.97 if bids == 0 else 0.85), -3)
    dl = r.get("bid_deadline_tick")
    return {
        "fit": fit, "why": why, "window": window(r, tick), "ceiling_usd": ceiling, "bid_count": bids,
        "ticks_to_bid_deadline": (dl - tick) if dl is not None else None,
        "delivery_deadline_tick": r.get("deadline_tick"), "target_node": tgt, "max_winners": r.get("max_winners"),
        "suggested_ask_usd": ask, "bond_usd": round(ask * 0.10), "bond_pct_of_cash_note": "plan v2: bond <= 15% of cash",
    }


def diff(c, rfps, cons, tick):
    """Compare a poll against stored state. Returns alert dicts (no side effects beyond the rfps/consortiums tables)."""
    out = []
    for r in rfps:
        rid = r.get("id") or r.get("rfp_id")
        if not rid:
            continue
        a = assess(r, tick)
        row = c.execute("SELECT status, bid_count, body_json FROM rfps WHERE id=?", (rid,)).fetchone()
        awarded = r.get("awarded_bidders") or {}
        status = "awarded" if awarded else a["window"]
        if row is None:
            out.append(dict(kind="NEW", rfp_id=rid, r=r, a=a))
            if a["window"] == "open":
                out.append(dict(kind="OPEN", rfp_id=rid, r=r, a=a))
            c.execute("INSERT INTO rfps VALUES (?,?,?,?,?,?)", (rid, tick, tick, status, a["bid_count"], json.dumps(r)))
            continue
        old_status, old_bids, old_body = row
        old_awarded = (json.loads(old_body).get("awarded_bidders") or {}) if old_body else {}
        if status == "open" and old_status == "upcoming":
            out.append(dict(kind="OPEN", rfp_id=rid, r=r, a=a))
        if a["bid_count"] != (old_bids or 0):
            out.append(dict(kind="BIDS", rfp_id=rid, r=r, a=a, prev=old_bids))
        if awarded and awarded != old_awarded:
            out.append(dict(kind="AWARD", rfp_id=rid, r=r, a=a, awarded=awarded))
        if status == "open" and a["ticks_to_bid_deadline"] is not None and a["ticks_to_bid_deadline"] <= 40 \
                and not c.execute("SELECT 1 FROM alerts WHERE kind='CLOSING' AND rfp_id=?", (rid,)).fetchone():
            out.append(dict(kind="CLOSING", rfp_id=rid, r=r, a=a))
        c.execute("UPDATE rfps SET last_seen_tick=?, status=?, bid_count=?, body_json=? WHERE id=?",
                  (tick, status, a["bid_count"], json.dumps(r), rid))
    for k in cons or []:
        cid = k.get("id") or k.get("consortium_id")
        if cid and not c.execute("SELECT 1 FROM consortiums WHERE id=?", (cid,)).fetchone():
            c.execute("INSERT INTO consortiums VALUES (?,?,?)", (cid, tick, json.dumps(k)))
            out.append(dict(kind="CONSORTIUM", rfp_id=cid, r=k, a={"fit": "REVIEW", "why": "new consortium: check open legs"}))
    c.commit()
    return out


class Brief:
    def __init__(self, key):
        self.key, self.calls = key, []
        self.client = None
        if LLM and key:
            try:
                import anthropic
                self.client = anthropic.Anthropic(api_key=key)
            except Exception as e:  # SDK missing: rules-only mode
                print(f"rfp-watch: LLM off ({e})", flush=True)

    def write(self, al):
        if not self.client:
            return None
        now = time.time()
        self.calls = [t for t in self.calls if now - t < 3600]
        if len(self.calls) >= LLM_MAX_PER_HOUR:
            return None
        self.calls.append(now)
        prompt = ("You are the Market Analyst on a Space Race team. Agents propose only; a human decides. In <=4 short "
                  "lines: is this RFP worth bidding for us, the main delivery risk, and a suggested ask. Our facts: cash "
                  "~$1.13M, no assets in orbit, launches to leo_return proven 7/7, our last 6 compute buses all died "
                  "from coolant leak + overheating, bond is 10% of ask and lost on default.\n\nEvent: " + al["kind"] +
                  "\nRFP: " + json.dumps(al["r"])[:2500] + "\nRule assessment: " + json.dumps(al["a"]))
        try:
            m = self.client.messages.create(model=MODEL, max_tokens=600,
                                            messages=[{"role": "user", "content": prompt}])
            if m.stop_reason == "refusal":
                return None
            return "".join(b.text for b in m.content if getattr(b, "type", "") == "text").strip()[:1200] or None
        except Exception as e:
            print(f"rfp-watch: brief failed: {e}", flush=True)
            return None


def file_ticket(al, brief):
    a = al["a"]
    sev = {"OPEN": "warn", "CLOSING": "warn", "NEW": "info", "AWARD": "info", "BIDS": "info", "CONSORTIUM": "info"}[al["kind"]]
    if a.get("fit") in ("MAYBE", "REVIEW") and al["kind"] in ("OPEN", "CLOSING", "NEW"):
        sev = "crit" if al["kind"] != "NEW" else "warn"
    title = f"RFP {al['kind']}: {al['r'].get('title') or al['rfp_id']} [fit {a.get('fit')}]"
    body = {"subsystem": "commerce", "severity": sev, "title": title[:200], "created_by": "rfp-watch",
            "payload": {"rfp_id": al["rfp_id"], "assessment": a, "brief": brief,
                        "note": "PROPOSAL ONLY. A human approves any submit_rfp_bid (bond = 10% of ask)."}}
    try:
        req = urllib.request.Request(OPS + "/api/tickets", data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=5)).get("id")
    except Exception:
        return None


def poll(c, env, brief, quiet=False):
    url = env.get("SPACERACE_API_URL", "").rstrip("/")
    d = get_json(url + "/v1/rfps", env.get("SPACERACE_API_TOKEN"))
    rfps = d if isinstance(d, list) else (d.get("rfps") or d.get("items") or [])
    cons = [] if isinstance(d, list) else (d.get("consortiums") or [])
    try:
        tick = int(get_json(url + "/v1/health").get("tick"))
    except Exception:
        tick = int(c.execute("SELECT COALESCE(MAX(last_seen_tick),0) FROM rfps").fetchone()[0])
    first_run = c.execute("SELECT COUNT(*) FROM rfps").fetchone()[0] == 0
    alerts = diff(c, rfps, cons, tick)
    if first_run:   # seed: remember the past quietly, alert only on what is still biddable or upcoming
        alerts = [al for al in alerts if al["a"].get("window") in ("open", "upcoming") or al["kind"] == "CONSORTIUM"]
    for al in alerts:
        a = al["a"]
        detail = json.dumps(a)
        b = brief.write(al) if (al["kind"] == "CONSORTIUM" or (al["kind"] in ("NEW", "OPEN", "CLOSING") and a.get("window") in ("open", "upcoming"))) else None
        tid = file_ticket(al, b)
        c.execute("INSERT INTO alerts (tick, at, kind, rfp_id, fit, title, detail, brief, ticket_id) VALUES (?,?,?,?,?,?,?,?,?)",
                  (tick, time.time(), al["kind"], al["rfp_id"], a.get("fit"), al["r"].get("title"), detail, b, tid))
        print(f"RFP {al['kind']} t{tick} {al['rfp_id']} fit={a.get('fit')} window={a.get('window')} "
              f"ceiling=${a.get('ceiling_usd', 0):,.0f} bids={a.get('bid_count')} "
              f"to_deadline={a.get('ticks_to_bid_deadline')} :: {al['r'].get('title')}", flush=True)
    c.execute("INSERT OR REPLACE INTO state VALUES ('last_poll', ?)",
              (json.dumps({"tick": tick, "at": time.time(), "rfps": len(rfps), "consortiums": len(cons),
                           "open": sum(1 for r in rfps if window(r, tick) == "open")}),))
    c.commit()
    return tick, alerts


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        c = db()
        p = self.path.split("?")[0]
        if p in ("/healthz", "/api/status", "/"):
            st = c.execute("SELECT v FROM state WHERE k='last_poll'").fetchone()
            last = json.loads(st[0]) if st else None
            ok = bool(last) and time.time() - last["at"] < POLL_S * 6
            opn = [dict(zip(("id", "status", "bid_count", "body"), r)) for r in
                   c.execute("SELECT id, status, bid_count, body_json FROM rfps WHERE status='open'")]
            for o in opn:
                o["assessment"] = assess(json.loads(o.pop("body")), (last or {}).get("tick", 0))
            return self._send(200 if ok or p != "/healthz" else 503,
                              {"ok": ok, "last_poll": last, "open_rfps": opn, "llm": LLM, "model": MODEL,
                               "mode": "propose-only (never bids)"})
        if p == "/api/rfps":
            return self._send(200, [dict(zip(("id", "first_seen", "last_seen", "status", "bids"), r)) for r in
                                    c.execute("SELECT id, first_seen_tick, last_seen_tick, status, bid_count FROM rfps")])
        if p == "/api/alerts":
            cols = ("id", "tick", "kind", "rfp_id", "fit", "title", "detail", "brief", "ticket_id")
            return self._send(200, [dict(zip(cols, r)) for r in c.execute(
                "SELECT id, tick, kind, rfp_id, fit, title, detail, brief, ticket_id FROM alerts ORDER BY id DESC LIMIT 100")])
        return self._send(404, {"error": "not found"})


def selftest():
    global DB
    import tempfile
    DB = os.path.join(tempfile.mkdtemp(), "t.db")
    c = db()
    ok = True

    def chk(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name)

    leo = {"id": "leo_relay", "kind": "comms_coverage", "title": "LEO relay", "payout": 225000.0, "bid_count": 0,
           "release_tick": 100, "bid_deadline_tick": 300, "deadline_tick": 5000, "target_node": "leo_return",
           "max_winners": 2, "awarded_bidders": {}}
    mars = dict(leo, id="mars_relay", target_node="low_mars_orbit", release_tick=100)
    pgm = {"id": "pgm", "kind": "commodity_delivery", "title": "PGM", "payout": 1250000.0, "bid_count": 0,
           "release_tick": 400, "bid_deadline_tick": 600, "awarded_bidders": {}}
    a1 = diff(c, [leo, mars, pgm], [], 90)
    chk("first sight -> NEW x3, nothing open yet", sorted(x["kind"] for x in a1) == ["NEW"] * 3)
    chk("LEO relay fit MAYBE", assess(leo, 90)["fit"] == "MAYBE")
    chk("Mars relay fit NO", assess(mars, 90)["fit"] == "NO")
    chk("reentry delivery fit NO", assess(pgm, 90)["fit"] == "NO")
    a2 = diff(c, [leo, mars, pgm], [], 120)
    chk("release passes -> OPEN for both relays, not the later PGM", sorted(x["rfp_id"] for x in a2 if x["kind"] == "OPEN") == ["leo_relay", "mars_relay"])
    a3 = diff(c, [dict(leo, bid_count=1), mars, pgm], [], 130)
    chk("bid count change -> BIDS", [x["kind"] for x in a3 if x["rfp_id"] == "leo_relay"] == ["BIDS"])
    a4 = diff(c, [dict(leo, bid_count=1), mars, pgm], [], 265)
    chk("<=40 ticks to deadline -> CLOSING", any(x["kind"] == "CLOSING" for x in a4))
    c.execute("INSERT INTO alerts (kind, rfp_id) VALUES ('CLOSING','leo_relay')")
    c.execute("INSERT INTO alerts (kind, rfp_id) VALUES ('CLOSING','mars_relay')")
    a5 = diff(c, [dict(leo, bid_count=1), mars, pgm], [], 270)
    chk("CLOSING not repeated", not any(x["kind"] == "CLOSING" for x in a5))
    a6 = diff(c, [dict(leo, bid_count=1, awarded_bidders={"co-1": 200000.0}), mars, pgm], [{"id": "cons-1"}], 400)
    chk("award -> AWARD; new consortium -> CONSORTIUM", {x["kind"] for x in a6} >= {"AWARD", "CONSORTIUM"})
    chk("suggested ask/bond sane", assess(leo, 90)["suggested_ask_usd"] == 218000 and assess(leo, 90)["bond_usd"] == 21800)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return ok


def main():
    if "--selftest" in sys.argv:
        sys.exit(0 if selftest() else 1)
    env = load_env()
    c = db()
    brief = Brief(env.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_API_KEY"))
    if "--once" in sys.argv:
        tick, alerts = poll(c, env, brief)
        print(f"poll ok at tick {tick}: {len(alerts)} alerts")
        return
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"rfp-watch up on 127.0.0.1:{PORT}, poll {POLL_S}s, llm={'on ' + MODEL if brief.client else 'off'}, propose-only",
          flush=True)
    fails = 0
    while True:
        try:
            poll(c, env, brief)
            fails = 0
        except Exception as e:
            fails += 1
            print(f"rfp-watch: poll error #{fails}: {e}", flush=True)
        time.sleep(min(POLL_S * (2 ** min(fails, 4)), 300))


if __name__ == "__main__":
    main()

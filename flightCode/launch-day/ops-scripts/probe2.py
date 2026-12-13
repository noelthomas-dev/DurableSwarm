import json, subprocess, time, urllib.request, urllib.error
BASE = "http://127.0.0.1:8410"
TOKEN = subprocess.run(["docker", "exec", "team-controller", "printenv", "CONTROLLER_HTTP_TOKEN"], capture_output=True, text=True).stdout.strip()
def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if method == "POST":
        h["Authorization"] = "Bearer " + TOKEN
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=12) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except ValueError:
            return e.code, {}
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def run_plan(pid, why, actions, cap, wait=8):
    _, st = req("GET", "/v1/status"); tick = st.get("tick")
    plan = {"plan_id": f"{pid}-{tick}", "mission_id": "manual", "rationale": why,
            "approval": {"required": True, "approved_by": "user (via omp 23:51 UTC: buy parts, prepare the best rocket; fully hands-off)", "approved_at_tick": tick},
            "steps": [{"step_name": pid, "target_tick": None, "preconditions": [], "actions": actions, "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": cap, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 120}
    code, res = req("POST", "/v1/plans", plan)
    d = {}
    for _ in range(wait):
        time.sleep(2.5)
        c, d = req("GET", "/v1/plans/" + plan["plan_id"])
        if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
    print(f"{pid}: submit {code} -> {d.get('status')} |", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:700], "|", str(d.get("error") or "")[:200])
print("== every receipt that ever mentioned vacuum or solar area")
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE summary LIKE '%vacuum%' OR summary LIKE '%solar_area%' OR summary LIKE '%m^2%' OR summary LIKE '%shipyard%' ORDER BY tick DESC", 8):
    print("   T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:420])
lb0 = sql("SELECT tick, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 1)
print("before:", lb0)
frame = "frame_orbital"
run_plan("bp-beam-a", "Free check: is a one-transmitter repair kit accepted as a blueprint, and does the server flag it vacuum-only?",
         [{"kind": "register_blueprint", "name": "probe-beam-repair-a", "frame": frame, "modules": [{"kind": "solar_power_transmitter", "count": 1}, {"kind": "radiator", "count": 1}, {"kind": "fabricator", "count": 1}]}], 100)
run_plan("buy-avionics-test", "Clean test: buy 1 t of avionics alone and read how the leaderboard values it, before stockpiling more.",
         [{"kind": "post_market_order", "node_id": "leo_freeflyer", "commodity": "avionics", "side": "buy", "limit_price": 12100.0, "quantity": 1.0, "ttl_ticks": 10}], 12500, wait=5)
time.sleep(40)
print("fills:", sql("SELECT tick, commodity, price, quantity, our_side FROM order_fills ORDER BY rowid DESC", 2))
for r in sql(f"SELECT tick, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' AND tick > {lb0[0]['tick']} ORDER BY tick", 6):
    print("after:", r)
for x in sql("SELECT tick, ok, summary FROM action_receipts ORDER BY tick DESC, rowid DESC", 5):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:300])

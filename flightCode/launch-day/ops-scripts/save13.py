import hashlib, json, subprocess, time, urllib.request, urllib.error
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
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def run_plan(pid, why, actions, cap, wait=10):
    _, st = req("GET", "/v1/status"); tick = st.get("tick")
    plan = {"plan_id": f"{pid}-{tick}", "mission_id": "relaunch-13", "rationale": why,
            "approval": {"required": True, "approved_by": "user (via omp 23:47-23:51 UTC: fix it now, buy parts; fully hands-off)", "approved_at_tick": tick},
            "steps": [{"step_name": pid, "target_tick": None, "preconditions": [], "actions": actions, "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": cap, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 120}
    code, res = req("POST", "/v1/plans", plan)
    d = {}
    for _ in range(wait):
        time.sleep(2.5)
        c, d = req("GET", "/v1/plans/" + plan["plan_id"])
        if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
    print(f"{pid}: submit {code} -> {d.get('status')} |", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:520], "|", str(d.get("error") or "")[:160])
BUS, STAGE = "asm-64713", "asm-64383"
print("bus before:", sql(f"SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = '{BUS}' AND health IS NOT NULL ORDER BY tick DESC", 1))
src = open("/root/swarm-hackathon/team-sample/site_sw/site_fdir_v4.py").read()
_, st = req("GET", "/v1/status")
name = f"site-{hashlib.sha256(src.encode()).hexdigest()[:8]}-manual-{st.get('tick')}"
run_plan("emergency-bind", "relaunch-13's bus has no site program: the controller is binding to the queue id of the deploy command instead of the assembly. Upload a fresh copy and bind it to the real assembly now.",
         [{"kind": "upload_site_autonomy", "name": name, "source": src},
          {"kind": "bind_site_autonomy", "assembly_id": BUS, "program_id": name},
          {"kind": "set_policy", "assembly_id": BUS, "enabled": True, "duty_cycle": 1.0}], 100)
run_plan("scrap-stage", "Spent upper stage is in the same orbit as our new bus. Scrap it: removes a collision and debris source and leaves metals and structural parts at leo_freeflyer for repairs.",
         [{"kind": "scrap_assembly", "assembly_id": STAGE}], 100, wait=6)
run_plan("buy-avionics", "Repairs in orbit need avionics as well as structural parts (0.28 t per repair). Buy 2 t from the sellers at leo_freeflyer so the new bus can repair itself.",
         [{"kind": "post_market_order", "node_id": "leo_freeflyer", "commodity": "avionics", "side": "buy", "limit_price": 12500.0, "quantity": 2.0, "ttl_ticks": 20}], 26000, wait=6)
time.sleep(20)
_, st = req("GET", "/v1/status"); tick = st.get("tick")
for x in sql(f"SELECT tick, ok, summary FROM action_receipts WHERE tick >= {int(tick) - 22} ORDER BY tick DESC", 14):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:230])
print("bus after:", sql(f"SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = '{BUS}' AND health IS NOT NULL ORDER BY tick DESC", 2))
print("fills:", sql("SELECT * FROM order_fills ORDER BY rowid DESC", 2))
print("controller: tick", tick, "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0), "| open missions", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")], "| last", [(m.get("id"), m.get("state")) for m in (st.get("missions") or [])[-2:]])

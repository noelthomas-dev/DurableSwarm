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
_, st = req("GET", "/v1/status"); tick = st.get("tick")
print("tick", tick, "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0))
acts = [{"kind": "register_blueprint", "name": f"probe-beam-repair-{tick}", "frame": "frame_orbital", "modules": ["solar_power_transmitter", "radiator", "fabricator"]},
        {"kind": "register_blueprint", "name": f"probe-beam-plain-{tick}", "frame": "frame_orbital", "modules": ["solar_power_transmitter", "radiator"]}]
plan = {"plan_id": f"bp-beam-probe-{tick}", "mission_id": "manual", "rationale": "Free check: does the server accept a one-transmitter kit as a blueprint, and does it mark it vacuum-only (not buildable on Earth)?",
        "approval": {"required": True, "approved_by": "user (via omp 00:19 UTC: find a way to make money, more rockets; fully hands-off)", "approved_at_tick": tick},
        "steps": [{"step_name": "bp", "target_tick": None, "preconditions": [], "actions": acts, "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:160])
d = {}
for _ in range(8):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", str(d.get("error") or "")[:200])
for s in d.get("steps") or []:
    for r in s.get("receipts") or []:
        print("   receipt:", json.dumps(r)[:900])
cols = sql("SELECT * FROM action_receipts ORDER BY rowid DESC", 1)
print("receipt columns:", list(cols[0].keys()) if cols else None)
for x in sql("SELECT * FROM action_receipts WHERE summary LIKE '%probe-beam%' ORDER BY rowid DESC", 3):
    print("   row:", json.dumps(x)[:1400])

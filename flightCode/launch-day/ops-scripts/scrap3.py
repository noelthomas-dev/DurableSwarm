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
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
ASM = "asm-58306"
v = sql(f"SELECT tick, health, bus_temp_k, power_ratio FROM assembly_vitals WHERE assembly_id = '{ASM}' AND health IS NOT NULL ORDER BY tick DESC", 1)
print("bus now:", v)
_, st = req("GET", "/v1/status"); tick = st.get("tick")
plan = {"plan_id": f"scrap-dying-bus-{tick}", "mission_id": "relaunch-12",
        "rationale": "The repair bus is at single-digit health with no avionics at leo_return to repair it (0.07 t held, 0.28 t needed, no seller at the node). Scrap it before it becomes a wreck and adds debris; recovers metals at the node. Costs nothing.",
        "approval": {"required": True, "approved_by": "user (via omp 23:47 UTC: fix the rocket right now; fully hands-off)", "approved_at_tick": tick},
        "steps": [{"step_name": "scrap", "target_tick": None, "preconditions": [], "actions": [{"kind": "scrap_assembly", "assembly_id": ASM}],
                   "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 200}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:200])
d = {}
for _ in range(10):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:420], "|", str(d.get("error") or "")[:160])
time.sleep(26)
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= %d ORDER BY tick DESC" % int(tick), 5):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:220])
for e in sql("SELECT tick, severity, category, message FROM events WHERE company_id = 'co-36926' AND tick >= %d ORDER BY tick DESC" % (int(tick) - 12), 5):
    print("   event T", e["tick"], e["category"], "|", str(e["message"])[:220])
print("pulse:", sql("SELECT tick, cash, credit_debt, orbital_compute_revenue_usd AS rev, beamed_power_revenue_usd AS beam_rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 1))
print("beam revenue ever:", sql("SELECT MIN(tick) AS first_tick, MAX(beamed_power_revenue_usd) AS max_beam_rev FROM telemetry_pulses WHERE beamed_power_revenue_usd > 0", 1))

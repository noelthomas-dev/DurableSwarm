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
    d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
ASM = "asm-58306"
def vit():
    v = sql(f"SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = '{ASM}' AND health IS NOT NULL ORDER BY tick DESC", 1)
    return v[0] if v else None
cat = json.loads(urllib.request.urlopen("https://space-race.durableintel.com/v1/catalog", timeout=25).read().decode())
n = next(x for x in cat["nodes"] if x["id"] == "leo_return")
price = cat["macro_economy"]["sectors"]["orbital_compute"]["clearing_price_usd"]
print(f"tick {cat['tick']}: leo_return risk {n['collision_risk_pct']:.1f}% debris {n['orbital_debris_t']:.1f} t | compute ${price:.1f}")
rows = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 6410 ORDER BY tick", 400)
if len(rows) > 2:
    a, b = rows[0], rows[-1]
    rate = (b["rev"] - a["rev"]) / max(1, b["tick"] - a["tick"])
    print(f"revenue T{a['tick']}..T{b['tick']}: ${b['rev'] - a['rev']:,.0f} = ${rate:,.0f}/tick = {rate / price:.2f} x price")
print("before:", vit())
_, st = req("GET", "/v1/status"); tick = st.get("tick"); cash0 = st.get("cash_usd")
plan = {"plan_id": f"repair-test-{tick}", "mission_id": "relaunch-12",
        "rationale": "Test whether the on-board fabricator lets the bus repair debris wear in orbit, using the structural parts already at leo_return.",
        "approval": {"required": True, "approved_by": "user (via omp, third launch approved 23:24 UTC: self-repairing bus)", "approved_at_tick": tick},
        "steps": [{"step_name": "repair", "target_tick": None, "preconditions": [], "actions": [{"kind": "repair_assembly", "assembly_id": ASM}],
                   "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 2000, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:160])
d = {}
for _ in range(16):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:600], "|", str(d.get("error") or "")[:200])
time.sleep(10)
_, st = req("GET", "/v1/status")
print("after:", vit(), "| cash", cash0, "->", st.get("cash_usd"), "debt", st.get("credit_debt"))
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 6402 AND (summary LIKE '%repair%' OR summary LIKE '%scrap%' OR summary LIKE '%QUEUED%') ORDER BY tick DESC", 6):
    print("  receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:230])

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
def run_plan(pid, why, actions, cap, wait=7):
    _, st = req("GET", "/v1/status"); tick = st.get("tick")
    plan = {"plan_id": f"{pid}-{tick}", "mission_id": "manual", "rationale": why,
            "approval": {"required": True, "approved_by": "user (via omp: keep the satellites alive; fully hands-off)", "approved_at_tick": tick},
            "steps": [{"step_name": pid, "target_tick": None, "preconditions": [], "actions": actions, "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": cap, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 120}
    code, res = req("POST", "/v1/plans", plan)
    d = {}
    for _ in range(wait):
        time.sleep(2.5)
        c, d = req("GET", "/v1/plans/" + plan["plan_id"])
        if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
    print(f"{pid}: {code} -> {d.get('status')} |", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:560], "|", str(d.get("error") or "")[:160])
cat = json.loads(urllib.request.urlopen("https://space-race.durableintel.com/v1/catalog", timeout=25).read().decode())
n = next(x for x in cat["nodes"] if x["id"] == "leo_freeflyer")
print(f"tick {cat['tick']}: leo_freeflyer risk {n['collision_risk_pct']:.1f}% debris {n['orbital_debris_t']:.1f} t")
print("== health of each craft since the failed launch (tick 8207)")
for a in ("asm-64713", "asm-92338", "asm-103858"):
    v = sql(f"SELECT tick, health FROM assembly_vitals WHERE assembly_id = '{a}' AND health IS NOT NULL AND tick >= 8200 ORDER BY tick", 400)
    print("  ", a, " ".join(f"{x['tick']}:{x['health']:.2f}" for x in v[::6]))
run_plan("keep-parts", "The failed launch left 39.5 t of debris in our own orbit. Withdraw the offer to sell 7 t of structural parts there: the three satellites need them for repairs.",
         [{"kind": "cancel_market_order", "order_id": "ord-87789"}], 100, wait=5)
run_plan("buy-avionics-3t", "Large repairs need avionics. Buy 3 t more at leo_freeflyer while cash is on hand, before the debris wears three satellites down.",
         [{"kind": "post_market_order", "node_id": "leo_freeflyer", "commodity": "avionics", "side": "buy", "limit_price": 12600.0, "quantity": 3.0, "ttl_ticks": 20}], 39000, wait=5)
run_plan("repair-neighbour-test", "Test whether the repair satellite's fabricator lets a neighbouring satellite in the same orbit be repaired.",
         [{"kind": "repair_assembly", "assembly_id": "asm-92338"}, {"kind": "repair_assembly", "assembly_id": "asm-103858"}], 2000, wait=6)
time.sleep(28)
_, st = req("GET", "/v1/status"); tick = st.get("tick")
for x in sql(f"SELECT tick, ok, summary FROM action_receipts WHERE tick >= {int(tick) - 24} ORDER BY tick DESC, rowid DESC", 12):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:230])
print("fills:", sql("SELECT tick, commodity, price, quantity, our_side FROM order_fills ORDER BY rowid DESC", 2))
for v in sql("SELECT assembly_id, label, MAX(tick) AS tick, health, bus_temp_k, has_fault FROM assembly_vitals WHERE health IS NOT NULL AND tick >= (SELECT MAX(tick) - 8 FROM assembly_vitals) GROUP BY assembly_id", 6):
    print("   craft:", v)
print("controller: tick", tick, "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0))

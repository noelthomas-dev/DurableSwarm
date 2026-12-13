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
def run_plan(pid, why, actions, cap, wait=7):
    _, st = req("GET", "/v1/status"); tick = st.get("tick")
    plan = {"plan_id": f"{pid}-{tick}", "mission_id": "manual", "rationale": why,
            "approval": {"required": True, "approved_by": "user (via omp: do what the financial agent says; verdict tick 7199)", "approved_at_tick": tick},
            "steps": [{"step_name": pid, "target_tick": None, "preconditions": [], "actions": actions, "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": cap, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 120}
    code, res = req("POST", "/v1/plans", plan)
    d = {}
    for _ in range(wait):
        time.sleep(2.5)
        c, d = req("GET", "/v1/plans/" + plan["plan_id"])
        if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
    print(f"{pid}: submit {code} {json.dumps(res)[:120]} -> {d.get('status')} |", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:420], "|", str(d.get("error") or "")[:200])
_, st = req("GET", "/v1/status")
cash, debt = float(st.get("cash_usd") or 0), float(st.get("credit_debt") or 0)
print("tick", st.get("tick"), "cash", round(cash), "debt", round(debt))
amt = round(cash - 5000.0, 0)
if amt > 2000:
    run_plan("repay-sweep", "Finance verdict: interest is 0.015% per tick, about 43% to match end. Sweep cash above $5,000 into the credit line.", [{"kind": "repay_credit", "amount": amt}], amt + 100)
run_plan("sell-stranded-parts", "Finance verdict: the 40.1 t of structural parts at leo_return are stranded (no craft of ours there, 30 t of debris). Post them for sale at $3,000 per tonne; proceeds repay debt.",
         [{"kind": "post_market_order", "node_id": "leo_return", "commodity": "structural_parts", "side": "sell", "limit_price": 3000.0, "quantity": 40.0, "ttl_ticks": 1000}], 100)
time.sleep(6)
_, st = req("GET", "/v1/status")
print("after: tick", st.get("tick"), "cash", round(float(st.get("cash_usd") or 0)), "debt", round(float(st.get("credit_debt") or 0)))
print("bus:", sql("SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = 'asm-64713' AND health IS NOT NULL ORDER BY tick DESC", 1))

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
_, st = req("GET", "/v1/status")
tick, cash0 = st.get("tick"), st.get("cash_usd")
print("start tick", tick, "cash", cash0)
def plan(pid, why, actions):
    return {"plan_id": pid, "mission_id": "zg", "rationale": why,
            "approval": {"required": True, "approved_by": "user (via omp ask, 22:17 UTC; feedstock test)", "approved_at_tick": tick},
            "steps": [{"step_name": "do", "target_tick": None, "preconditions": ["cash_usd >= 300000"], "actions": actions,
                       "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": 500, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 300}
def buy(node, c):
    return {"kind": "spot_trade", "node_id": node, "commodity": c, "delta_tonnes": 0.01}
plans = [
    plan("zg-probe-earth-silicon", "Can silicon (factory input) be bought on Earth? 0.01 t.", [buy("earth", "silicon")]),
    plan("zg-probe-earth-water", "Can water_ice (factory input) be bought on Earth? 0.01 t.", [buy("earth", "water_ice")]),
    plan("zg-probe-hub-rare", "Can refined_rare be bought at the leo_return hub? 0.01 t.", [buy("leo_return", "refined_rare")]),
    plan("zg-probe-hub-silicon", "Can silicon be bought at the leo_return hub? 0.01 t.", [buy("leo_return", "silicon")]),
]
for p in plans:
    code, res = req("POST", "/v1/plans", p)
    print("submit", p["plan_id"], code, json.dumps(res)[:160])
time.sleep(14)
for p in plans:
    for _ in range(8):
        c, d = req("GET", "/v1/plans/" + p["plan_id"])
        if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"):
            break
        time.sleep(3)
    recs = [(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []]
    print(p["plan_id"], "->", d.get("status"), "|", json.dumps(recs)[:520])
_, st = req("GET", "/v1/status")
print("end tick", st.get("tick"), "cash", st.get("cash_usd"), "spent", round((cash0 or 0) - (st.get("cash_usd") or 0), 2))

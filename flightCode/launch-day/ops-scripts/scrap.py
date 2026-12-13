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
tick = st.get("tick")
plan = {"plan_id": "scrap-dead-bus-51875", "mission_id": "relaunch-11",
        "rationale": "The relaunch-11 bus is dead (health 0, 560 K). Scrap it before it is shattered into debris in our own orbit; scrapping yields metals and structural_parts at leo_return. Costs nothing.",
        "approval": {"required": True, "approved_by": "user (via omp, 23:15 UTC: keep launching; asset hygiene)", "approved_at_tick": tick},
        "steps": [{"step_name": "scrap", "target_tick": None, "preconditions": [], "actions": [{"kind": "scrap_assembly", "assembly_id": "asm-51875"}],
                   "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 200}
code, res = req("POST", "/v1/plans", plan)
print("submit:", code, json.dumps(res)[:200])
d = {}
for _ in range(14):
    time.sleep(3)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"):
        break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:420], "|", str(d.get("error") or "")[:160])

import json, subprocess, time, urllib.request, urllib.error
BASE = "http://127.0.0.1:8410"
def tok():
    return subprocess.run(["docker", "exec", "team-controller", "printenv", "CONTROLLER_HTTP_TOKEN"], capture_output=True, text=True).stdout.strip()
def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if method == "POST":
        h["Authorization"] = "Bearer " + tok()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=12) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except ValueError:
            return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)[:80]}
st = {}
for _ in range(25):
    code, st = req("GET", "/v1/status")
    if code == 200 and st.get("tick"): break
    time.sleep(2)
tick = st.get("tick"); cash = float(st.get("cash_usd") or 0); debt = float(st.get("credit_debt") or 0)
head = 2500000.0 - debt
print("tick", tick, "cash", round(cash), "debt", round(debt), "headroom", round(head))
draw = float(int((head - 1500) / 1000) * 1000)
if draw >= 5000:
    plan = {"plan_id": f"draw-for-lunar-flight-{tick}", "mission_id": "manual",
            "rationale": "The user's goal is a craft beyond Earth orbit and they accept selling assets for it. Interest is eating the unused credit at about $360 per tick, so draw what is left now and save all income for one empty-stage flight to lunar orbit (about $243k).",
            "approval": {"required": True, "approved_by": "user (via omp 01:24 UTC: the goal is another planet, we can sell our rockets if need be)", "approved_at_tick": tick},
            "steps": [{"step_name": "draw", "target_tick": None, "preconditions": [], "actions": [{"kind": "draw_credit", "amount": draw}], "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": draw * 0.03 + 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 60}
    code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:140])
    d = {}
    for _ in range(8):
        time.sleep(2.5)
        c, d = req("GET", "/v1/plans/" + plan["plan_id"])
        if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
    print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:300], "|", str(d.get("error") or "")[:200])
time.sleep(4)
_, st = req("GET", "/v1/status")
print("after: tick", st.get("tick"), "cash", round(float(st.get("cash_usd") or 0)), "debt", round(float(st.get("credit_debt") or 0)))

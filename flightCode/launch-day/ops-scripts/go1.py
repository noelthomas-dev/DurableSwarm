import json, subprocess, sys, time, urllib.request, urllib.error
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
def tl(after_at):
    _, d = req("GET", "/v1/timeline")
    return [r for r in d.get("timeline", []) if (r.get("at") or 0) > after_at and "p2p1usd" not in str(r.get("msg"))]
t0 = time.time()
_, st = req("GET", "/v1/status")
tick, cash0 = st.get("tick"), st.get("cash_usd")
print("start tick", tick, "cash", cash0, "freeze", (st.get("launch_freeze") or {}).get("tick"))
# ---- A. feedstock test trade
plan = json.load(open("/tmp/fix2-in/plan_a_feedstock_test.json"))
plan["approval"]["approved_by"] = "user (via omp ask, 22:17 UTC)"
plan["approval"]["approved_at_tick"] = tick
code, res = req("POST", "/v1/plans", plan)
print("plan submit:", code, json.dumps(res)[:300])
ok_trade = False
if code == 202:
    for _ in range(20):
        time.sleep(2)
        c, d = req("GET", "/v1/plans/" + plan["plan_id"])
        s = json.dumps(d)
        status = d.get("status") or (d.get("plan") or {}).get("status")
        if status in ("done", "failed", "aborted", "expired", "rejected"):
            print("plan status:", status)
            print("plan detail:", s[:1400])
            ok_trade = status == "done"
            break
    else:
        print("plan still not finished:", s[:900])
for r in tl(t0):
    print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), str(r.get("msg"))[:300])
if not ok_trade:
    print("RESULT: feedstock test did not complete ok -> NOT confirming the launch")
    sys.exit(2)
# ---- B. confirm (freeze stays on: stand runs, purchases are held)
t1 = time.time()
code, res = req("POST", "/v1/launch/confirm", {"by": "user via omp ask 22:17Z; stand first, freeze held until it passes"})
print("confirm:", code, json.dumps(res)[:400])
if code != 200:
    sys.exit(3)
seen, done = set(), None
for _ in range(40):
    time.sleep(3)
    for r in tl(t1):
        k = (r.get("at"), r.get("msg"))
        if k in seen:
            continue
        seen.add(k)
        m = str(r.get("msg"))
        print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), m[:900 if r.get("kind") in ("hitl", "qualify") else 320])
        if "relaunch-9" in m and ("-> QUALIFIED" in m or "-> FAILED" in m):
            done = m
    if done:
        break
_, st = req("GET", "/v1/status")
print("end tick", st.get("tick"), "cash", st.get("cash_usd"), "spent", round((cash0 or 0) - (st.get("cash_usd") or 0), 2), "freeze", (st.get("launch_freeze") or {}).get("tick"))
print("missions:", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("id") in ("relaunch-8", "relaunch-9")])
print("RESULT:", done or "no QUALIFIED/FAILED transition seen within the wait")

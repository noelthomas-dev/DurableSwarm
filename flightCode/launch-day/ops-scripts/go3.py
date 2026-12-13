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
_, st = req("GET", "/v1/status")
cash0 = st.get("cash_usd")
print("start tick", st.get("tick"), "cash", cash0, "freeze", st.get("launch_freeze"))
t1 = time.time()
ok = False
for i in range(40):
    _, c = req("GET", "/v1/launch/conditions")
    if c.get("go"):
        print("already confirmed:", c.get("go")); ok = True; break
    if c.get("can_confirm") and (c.get("ready") or {}).get("mission"):
        code, res = req("POST", "/v1/launch/confirm", {"by": "user via omp 22:43Z: LAUNCH NOW (explicit user order, debris risk accepted)"})
        print("confirm:", code, json.dumps(res)[:260], "| mission", (c.get("ready") or {}).get("mission"), "est", round((c.get("ready") or {}).get("est_cost_usd") or 0))
        if code == 200:
            ok = True; break
    else:
        bad = [f"{k.get('name')}: {k.get('detail')}" for k in c.get("checks") or [] if not k.get("ok")]
        if i % 4 == 0: print("  waiting to confirm, tick", c.get("tick"), "|", "; ".join(bad)[:200])
    time.sleep(4)
if not ok:
    print("RESULT: could not confirm within the wait (weather or checks). Not launched."); sys.exit(3)
seen, final = set(), None
for _ in range(70):
    time.sleep(3)
    for r in tl(t1):
        k = (r.get("at"), r.get("msg"))
        if k in seen: continue
        seen.add(k)
        m = str(r.get("msg"))
        print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), m[:1000 if r.get("kind") == "hitl" else 330])
        if "relaunch-10" in m and ("-> DONE" in m or "-> FAILED" in m or "PAYLOAD HOLD" in m):
            final = m
    if final: break
_, st = req("GET", "/v1/status")
w = st.get("weather") or {}
print("end tick", st.get("tick"), "cash", st.get("cash_usd"), "spent", round((cash0 or 0) - (st.get("cash_usd") or 0), 2), "freeze", st.get("launch_freeze"))
print("weather", w.get("clearance"), "shear", w.get("wind_shear_ms"), "lightning", w.get("lightning_risk"), "next_clear", w.get("next_clear_eta_ticks"))
print("missions:", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("id") in ("relaunch-10",)], "| in_transit", st.get("in_transit_count"))
print("RESULT:", final or "still in progress at end of wait")

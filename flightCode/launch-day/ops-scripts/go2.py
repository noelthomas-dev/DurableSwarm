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
frz = st.get("launch_freeze")
print("start tick", st.get("tick"), "cash", cash0, "freeze_tick", (frz or {}).get("tick"))
if not frz:
    print("STOP: launch freeze is not set; a confirm would buy and fly. Not confirming."); sys.exit(4)
_, c = req("GET", "/v1/launch/conditions")
print("ready:", json.dumps(c.get("ready"))[:200], "| can_confirm:", c.get("can_confirm"))
for k in c.get("checks") or []:
    if not k.get("ok"): print("  FAIL", k.get("name"), "|", k.get("detail"))
if not c.get("can_confirm") or (c.get("ready") or {}).get("mission") != "relaunch-9":
    print("STOP: not confirmable right now"); sys.exit(5)
t1 = time.time()
code, res = req("POST", "/v1/launch/confirm", {"by": "user via omp 22:25Z: STAND TEST ONLY, freeze held, mission aborted after"})
print("confirm:", code, json.dumps(res)[:300])
if code != 200:
    sys.exit(3)
seen, done = set(), None
for _ in range(45):
    time.sleep(3)
    for r in tl(t1):
        k = (r.get("at"), r.get("msg"))
        if k in seen: continue
        seen.add(k)
        m = str(r.get("msg"))
        print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), m[:1100 if r.get("kind") == "hitl" else 420])
        if "relaunch-9" in m and ("-> QUALIFIED" in m or "-> FAILED" in m):
            done = m
    if done: break
print("RESULT:", done or "no QUALIFIED/FAILED transition seen within the wait")
_, ms = req("GET", "/v1/missions/relaunch-9")
print("mission state before abort:", ms.get("state"))
if ms.get("state") not in ("FAILED", "DONE"):
    code, res = req("POST", "/v1/clear/abort-relaunch-9")
    print("abort relaunch-9:", code, json.dumps(res)[:200])
    time.sleep(5)
    _, ms = req("GET", "/v1/missions/relaunch-9")
    print("mission state after abort:", ms.get("state"))
for r in tl(t1):
    k = (r.get("at"), r.get("msg"))
    if k in seen: continue
    seen.add(k); print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), str(r.get("msg"))[:300])
_, st = req("GET", "/v1/status")
print("end tick", st.get("tick"), "cash", st.get("cash_usd"), "spent", round((cash0 or 0) - (st.get("cash_usd") or 0), 2), "freeze_tick", (st.get("launch_freeze") or {}).get("tick"))
print("open missions:", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE",)])

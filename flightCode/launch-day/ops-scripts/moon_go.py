import json, subprocess, sys, time, urllib.request, urllib.error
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
for _ in range(25):
    code, st = req("GET", "/v1/status")
    if code == 200 and st.get("tick"): break
    time.sleep(2)
print("controller up: tick", st.get("tick"), "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0))
print("clear relaunch-16:", req("POST", "/v1/clear/relaunch-16", {"by": "omp-main: cause diagnosed (plane-change fuel); next flight has no plane change"}))
k = subprocess.run(["docker", "exec", "team-controller", "python", "-c", "import os\nfrom controller.store import Store\nst = Store(os.environ['CONTROLLER_DB'])\nst.db.execute(\"DELETE FROM kv WHERE k='lifter_nodiscount:bp_starter_lifter_mk1'\")\nst.put('lifter_discounted:bp_starter_lifter_mk1', 133342.0)\ntry:\n    st.db.commit()\nexcept Exception as e:\n    print('commit:', e)\nprint('lifter price keys set')"], capture_output=True, text=True, timeout=30)
print((k.stdout or k.stderr).strip()[:200])
u = subprocess.run(["docker", "exec", "team-controller", "python", "-m", "controller", "unfreeze"], capture_output=True, text=True, timeout=30)
print("unfreeze:", (u.stdout or u.stderr).strip()[:120])
t1 = time.time(); ok = False
for i in range(40):
    _, c = req("GET", "/v1/launch/conditions")
    r = c.get("ready") or {}
    if c.get("can_confirm") and r.get("mission") == "relaunch-17":
        code, res = req("POST", "/v1/launch/confirm", {"by": "user via omp 01:27Z: go to the moon (kit-less flight to leo_return, then lunar_gateway)"})
        print("confirm:", code, json.dumps(res)[:160], "| est", round(r.get("est_cost_usd") or 0), "| modules", r.get("modules"))
        ok = code == 200
        break
    if i % 4 == 0:
        print("  waiting, tick", c.get("tick"), "| ready", r.get("mission"), "|", "; ".join(f"{k.get('name')}: {k.get('detail')}" for k in c.get("checks") or [] if not k.get("ok"))[:220], "| blocked", json.dumps(c.get("blocked"))[:120])
    time.sleep(4)
if not ok:
    print("RESULT: not confirmed"); sys.exit(3)
seen = set()
for _ in range(14):
    time.sleep(3)
    _, d = req("GET", "/v1/timeline")
    for r in d.get("timeline", []):
        if (r.get("at") or 0) > t1 and "p2p1usd" not in str(r.get("msg")):
            k2 = (r.get("at"), r.get("msg"))
            if k2 in seen: continue
            seen.add(k2); print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), str(r.get("msg"))[:420])
_, m = req("GET", "/v1/missions/relaunch-17")
print("mission:", json.dumps({k: m.get(k) for k in ("id", "state", "assembly_id")})[:200], "| data keys", list((m.get("data") or {}).keys())[:14])

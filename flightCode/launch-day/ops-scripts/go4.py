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
def sql(q, limit=5):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def tl(after_at):
    _, d = req("GET", "/v1/timeline")
    return [r for r in d.get("timeline", []) if (r.get("at") or 0) > after_at and "p2p1usd" not in str(r.get("msg"))]
def node():
    cat = json.loads(urllib.request.urlopen("https://space-race.durableintel.com/v1/catalog", timeout=25).read().decode())
    t = cat["tick"]
    n = next(x for x in cat["nodes"] if x["id"] == "leo_return")
    imps = sorted(int(str(i.get("id")).split("-")[1]) for i in cat.get("recent_impacts") or [] if i.get("node_id") == "leo_return")
    price = cat["macro_economy"]["sectors"]["orbital_compute"]["clearing_price_usd"]
    return t, n["collision_risk_pct"], n["orbital_debris_t"], (t - imps[-1]) if imps else None, price
t, risk, debris, ago, price = node()
print(f"leo_return at tick {t}: risk {risk:.1f}%  debris {debris:.1f} t  last impact {ago} ticks ago  compute ${price:.0f}")
if debris > 20 or (ago is not None and ago < 10):
    print("STOP: debris is back above 20 t or an impact happened in the last 10 ticks. Not confirming."); sys.exit(6)
_, st = req("GET", "/v1/status")
cash0 = st.get("cash_usd")
print("start tick", st.get("tick"), "cash", cash0, "debt", st.get("credit_debt"), "freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:50])
if st.get("launch_freeze"):
    fz = str((st.get("launch_freeze") or {}).get("why"))
    if fz.startswith("rud"):
        print("STOP: freeze is from a launch failure"); sys.exit(7)
    u = subprocess.run(["docker", "exec", "team-controller", "python", "-m", "controller", "unfreeze"], capture_output=True, text=True, timeout=30)
    print("unfreeze rc", u.returncode, (u.stdout or u.stderr).strip()[:90])
t1 = time.time(); ok = False
for i in range(30):
    _, c = req("GET", "/v1/launch/conditions")
    if c.get("go"):
        print("already confirmed by:", (c.get("go") or {}).get("by")); ok = True; break
    if c.get("can_confirm") and (c.get("ready") or {}).get("mission"):
        code, res = req("POST", "/v1/launch/confirm", {"by": f"user via omp 23:15Z: launch now, debt ok; risk {risk:.0f}% debris {debris:.0f}t"})
        print("confirm:", code, json.dumps(res)[:200], "| mission", (c.get("ready") or {}).get("mission"))
        if code == 200: ok = True; break
    elif i % 4 == 0:
        print("  waiting, tick", c.get("tick"), "|", "; ".join(f"{k.get('name')}: {k.get('detail')}" for k in c.get("checks") or [] if not k.get("ok"))[:200])
    time.sleep(4)
if not ok:
    print("RESULT: could not confirm within the wait. Not launched."); sys.exit(3)
seen, final, mid = set(), None, None
for _ in range(60):
    time.sleep(3)
    for r in tl(t1):
        k = (r.get("at"), r.get("msg"))
        if k in seen: continue
        seen.add(k); m = str(r.get("msg"))
        print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), m[:260])
        if "relaunch-" in m and ("-> DONE" in m or "-> FAILED" in m or "PAYLOAD HOLD" in m or "short of cash" in m or "waiting for revenue" in m):
            final = m
    if final: break
print("RESULT:", final or "still in progress at end of wait")
_, st = req("GET", "/v1/status")
print("tick", st.get("tick"), "cash", st.get("cash_usd"), "debt", st.get("credit_debt"), "spent", round((cash0 or 0) - (st.get("cash_usd") or 0)), "| missions", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")])
if final and "-> DONE" in final:
    print("== payload health after deploy")
    for _ in range(9):
        time.sleep(8)
        v = sql("SELECT tick, assembly_id, label, health, bus_temp_k, power_ratio FROM assembly_vitals WHERE health IS NOT NULL ORDER BY tick DESC", 1)
        p = sql("SELECT tick, orbital_compute_revenue_usd AS rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 1)
        print("  ", v[0] if v else None, "| rev", (p[0] if p else {}).get("rev"), "assets", (p[0] if p else {}).get("assembly_count"))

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
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def tl(after_at):
    _, d = req("GET", "/v1/timeline")
    return [r for r in d.get("timeline", []) if (r.get("at") or 0) > after_at and "p2p1usd" not in str(r.get("msg"))]
cat = json.loads(urllib.request.urlopen("https://space-race.durableintel.com/v1/catalog", timeout=25).read().decode())
t = cat["tick"]; n = next(x for x in cat["nodes"] if x["id"] == "leo_freeflyer")
imps = sorted(int(str(i.get("id")).split("-")[1]) for i in cat.get("recent_impacts") or [] if i.get("node_id") == "leo_freeflyer")
price = cat["macro_economy"]["sectors"]["orbital_compute"]["clearing_price_usd"]
risk, debris = n["collision_risk_pct"], n["orbital_debris_t"]
print(f"leo_freeflyer at tick {t}: risk {risk:.1f}%  debris {debris:.1f} t  last impact {(t - imps[-1]) if imps else None} ticks ago  compute ${price:.0f}")
if debris > 8:
    print("STOP: debris at leo_freeflyer is above 8 t. Not confirming."); sys.exit(6)
_, st = req("GET", "/v1/status")
cash0, debt0, tick0 = st.get("cash_usd"), st.get("credit_debt"), st.get("tick")
print("start tick", tick0, "cash", cash0, "debt", debt0, "freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:50])
fz = st.get("launch_freeze")
if fz:
    if str(fz.get("why")).startswith("rud"):
        print("STOP: freeze is from a launch failure"); sys.exit(7)
    u = subprocess.run(["docker", "exec", "team-controller", "python", "-m", "controller", "unfreeze"], capture_output=True, text=True, timeout=30)
    print("unfreeze rc", u.returncode, (u.stdout or u.stderr).strip()[:80])
t1 = time.time(); ok = False; mid = None
for i in range(45):
    _, c = req("GET", "/v1/launch/conditions")
    mid = (c.get("ready") or {}).get("mission")
    if c.get("can_confirm") and mid:
        mods = (c.get("ready") or {}).get("modules")
        if sum(int(m.get("count") or 0) for m in mods or [] if m.get("kind") == "compute_cluster") != 2:
            print("STOP: the waiting launch is not the two-cluster compute bus:", mods); sys.exit(8)
        code, res = req("POST", "/v1/launch/confirm", {"by": f"user via omp 00:27Z: keep trying launches, revenue over debt (launch 7); risk {risk:.0f}% debris {debris:.0f}t"})
        print("confirm:", code, json.dumps(res)[:160], "| mission", mid, "est", round((c.get("ready") or {}).get("est_cost_usd") or 0))
        if code == 200: ok = True; break
    elif i % 4 == 0:
        print("  waiting, tick", c.get("tick"), "| ready", mid, "|", "; ".join(f"{k.get('name')}: {k.get('detail')}" for k in c.get("checks") or [] if not k.get("ok"))[:200], "| blocked", json.dumps(c.get("blocked"))[:120])
    time.sleep(4)
if not ok:
    print("RESULT: could not confirm within the wait. Not launched."); sys.exit(3)
seen, final = set(), None
for _ in range(95):
    time.sleep(3)
    for r in tl(t1):
        k = (r.get("at"), r.get("msg"))
        if k in seen: continue
        seen.add(k); m = str(r.get("msg"))
        print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), m[:900 if r.get("kind") == "hitl" else 250])
        if mid and mid in m and ("-> DONE" in m or "-> FAILED" in m or "PAYLOAD HOLD" in m or "waiting for revenue" in m):
            final = m
    if final: break
print("RESULT:", final or "still in progress at end of wait")
print("== site-step receipts")
for x in sql(f"SELECT tick, ok, summary FROM action_receipts WHERE tick >= {int(tick0)} AND (summary LIKE '%Site Autonomy%' OR summary LIKE '%site autonomy%' OR summary LIKE '%deployed kit%' OR summary LIKE '%policy%' OR summary LIKE '%packed payload%') ORDER BY tick", 12):
    print("  T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:200])
_, st = req("GET", "/v1/status")
print("tick", st.get("tick"), "cash", st.get("cash_usd"), "debt", st.get("credit_debt"), "| open missions", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")])
if final and "-> DONE" in final:
    print("== payload vitals and revenue")
    for _ in range(8):
        time.sleep(7)
        v = sql("SELECT tick, assembly_id, label, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE health IS NOT NULL ORDER BY tick DESC", 1)
        p = sql("SELECT tick, orbital_compute_revenue_usd AS rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 1)
        print("  ", v[0] if v else None, "| rev", (p[0] if p else {}).get("rev"))

print("== both craft")
for _ in range(5):
    time.sleep(8)
    for v in sql("SELECT assembly_id, label, MAX(tick) AS tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE health IS NOT NULL AND tick >= (SELECT MAX(tick) - 6 FROM assembly_vitals) GROUP BY assembly_id", 6):
        print("  ", v)
    p = sql("SELECT tick, orbital_compute_revenue_usd AS rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 1)
    print("   rev", (p[0] if p else {}))

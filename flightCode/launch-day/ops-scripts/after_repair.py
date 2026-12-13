import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def get(u):
    return json.loads(urllib.request.urlopen(u, timeout=15).read().decode())
print("== every receipt since deploy")
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 6403 ORDER BY tick", 40):
    print("  T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:240])
print("== bus health series")
rows = sql("SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = 'asm-58306' AND health IS NOT NULL ORDER BY tick", 400)
last = None
for x in rows:
    if last is None or x["health"] != last or x is rows[-1]:
        print("  T", x["tick"], "health", x["health"], "temp", x["bus_temp_k"], "power", x["power_ratio"], "fault", x["has_fault"])
    last = x["health"]
p = sql("SELECT tick, cash, credit_debt, orbital_compute_revenue_usd AS rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 1)
print("pulse:", p)
r2 = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 6440 ORDER BY tick", 400)
if len(r2) > 2:
    print(f"revenue T{r2[0]['tick']}..T{r2[-1]['tick']}: ${(r2[-1]['rev'] - r2[0]['rev']) / max(1, r2[-1]['tick'] - r2[0]['tick']):,.0f}/tick")
print("leaderboard:", sql("SELECT tick, rank, nev, cash_usd, credit_debt, off_earth_assets FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 1))
cat = get("https://space-race.durableintel.com/v1/catalog")
for nid in ("leo_return", "leo_freeflyer"):
    n = next(x for x in cat["nodes"] if x["id"] == nid)
    print(f"tick {cat['tick']}: {nid} risk {n['collision_risk_pct']:.1f}% debris {n['orbital_debris_t']:.1f} t")
imps = [i for i in cat.get("recent_impacts") or [] if i.get("node_id") == "leo_return"]
print("recent impacts at leo_return:", len(imps), "| latest:", json.dumps(imps[-2:])[:420])
st = get("http://127.0.0.1:8410/v1/status")
print("controller: tick", st.get("tick"), "cash", st.get("cash_usd"), "debt", st.get("credit_debt"), "| freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:40])
c = get("http://127.0.0.1:8410/v1/launch/conditions")
print("ready:", (c.get("ready") or {}).get("mission"), "can_confirm", c.get("can_confirm"), "| blocked", json.dumps(c.get("blocked"))[:160])

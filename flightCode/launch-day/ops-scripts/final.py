import json, subprocess, urllib.request, urllib.error
def get(u, t=20):
    try:
        return json.loads(urllib.request.urlopen(u, timeout=t).read().decode())
    except Exception as e:
        return {"error": str(e)[:160]}
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    except Exception as e:
        return [{"error": str(e)[:160]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
ev = get("https://space-race.durableintel.com/v1/event")
print("server event:", json.dumps(ev)[:500])
cat = get("https://space-race.durableintel.com/v1/catalog", 25)
print("catalog tick:", cat.get("tick"))
print("== our last pulses")
for p in sql("SELECT tick, cash, credit_debt, orbital_compute_revenue_usd AS rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 3):
    print("  ", p)
print("== our leaderboard rows at the end")
for r in sql("SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth, assemblies FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 4):
    print("  ", r)
mx = sql("SELECT MAX(tick) AS t FROM leaderboard", 1)[0]["t"]
print("teams at final tick", mx, ":", sql(f"SELECT COUNT(*) AS n FROM leaderboard WHERE tick = {mx}", 1))
print("== satellites at the end")
for v in sql("SELECT assembly_id, label, MAX(tick) AS tick, health, bus_temp_k, has_fault FROM assembly_vitals WHERE health IS NOT NULL AND tick >= (SELECT MAX(tick) - 12 FROM assembly_vitals) GROUP BY assembly_id", 6):
    print("  ", v)
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 9300 ORDER BY tick", 2000)
if len(r) > 2:
    print(f"revenue T{r[0]['tick']}..T{r[-1]['tick']}: ${(r[-1]['rev'] - r[0]['rev']) / max(1, r[-1]['tick'] - r[0]['tick']):,.0f}/tick; total counter {r[-1]['rev']:,.0f}")
print("== receipts after tick 9300")
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 9300 ORDER BY tick DESC, rowid DESC", 14):
    print("   T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:210])
st = get("http://127.0.0.1:8410/v1/status")
print("controller: tick", st.get("tick"), "cash", st.get("cash_usd"), "debt", st.get("credit_debt"), "| open", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")])
tl = get("http://127.0.0.1:8410/v1/timeline").get("timeline", [])
print("== controller timeline, last rows that are not sensor noise")
for row in [x for x in tl if x.get("kind") not in ("event",)][-14:]:
    print("   T", row.get("tick"), round(row.get("cash") or 0), row.get("kind"), str(row.get("msg"))[:240])

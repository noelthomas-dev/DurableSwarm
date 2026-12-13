import json, subprocess, urllib.request, urllib.error
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def get(u):
    return json.loads(urllib.request.urlopen(u, timeout=15).read().decode())
print("== the failed flight, in full")
for e in sql("SELECT tick, category, message FROM events WHERE company_id = 'co-36926' AND tick >= 8200 ORDER BY tick", 8):
    print("   T", e["tick"], e["category"], "|", str(e["message"])[:700])
print("== how much fuel the earlier flights to leo_freeflyer had for the plane change")
tl = get("http://127.0.0.1:8410/v1/timeline").get("timeline", [])
for row in tl:
    m = str(row.get("msg"))
    if row.get("kind") == "flight" and "plane-change" in m:
        print("   T", row.get("tick"), m[:260])
c = sql("SELECT * FROM flights ORDER BY rowid DESC", 1)
print("flights columns:", list(c[0].keys()) if c else None)
for f in sql("SELECT * FROM flights ORDER BY rowid DESC", 4):
    print("   ", json.dumps({k: v for k, v in f.items() if k not in ("body_json", "data_json", "trace_json")})[:520])
st = get("http://127.0.0.1:8410/v1/status")
print("controller: tick", st.get("tick"), "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0), "| freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:60], "| open", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")])
print("leaderboard:", sql("SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 2))
for v in sql("SELECT assembly_id, label, MAX(tick) AS tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE health IS NOT NULL AND tick >= (SELECT MAX(tick) - 8 FROM assembly_vitals) GROUP BY assembly_id", 6):
    print("   craft:", v)
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 8170 ORDER BY tick", 600)
if len(r) > 2:
    print(f"revenue T{r[0]['tick']}..T{r[-1]['tick']}: ${(r[-1]['rev'] - r[0]['rev']) / max(1, r[-1]['tick'] - r[0]['tick']):,.0f}/tick")

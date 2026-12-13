import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def get(u):
    return json.loads(urllib.request.urlopen(u, timeout=20).read().decode())
for v in sql("SELECT assembly_id, label, MAX(tick) AS tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE health IS NOT NULL AND tick >= (SELECT MAX(tick) - 8 FROM assembly_vitals) GROUP BY assembly_id", 8):
    print("craft:", v)
p = sql("SELECT tick, cash, credit_debt, orbital_compute_revenue_usd AS rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 1)
print("pulse:", p)
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 8290 ORDER BY tick", 600)
if len(r) > 2:
    print(f"revenue T{r[0]['tick']}..T{r[-1]['tick']}: ${(r[-1]['rev'] - r[0]['rev']) / max(1, r[-1]['tick'] - r[0]['tick']):,.0f}/tick")
cat = get("https://space-race.durableintel.com/v1/catalog")
n = next(x for x in cat["nodes"] if x["id"] == "leo_freeflyer")
print(f"tick {cat['tick']}: leo_freeflyer risk {n['collision_risk_pct']:.1f}% debris {n['orbital_debris_t']:.1f} t | compute ${cat['macro_economy']['sectors']['orbital_compute']['clearing_price_usd']:.1f}")
print("leaderboard:", sql("SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 1))
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 8286 ORDER BY tick DESC, rowid DESC", 6):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:200])

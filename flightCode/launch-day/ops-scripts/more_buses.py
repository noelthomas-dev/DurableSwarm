import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:160]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
print("== our NEV around the third launch (what a launch really costs in NEV)")
for t in (6300, 6370, 6384, 6400, 6420, 6480, 6560, 99999):
    r = sql(f"SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' AND tick <= {t} ORDER BY tick DESC", 1)
    print("  ", r[0] if r else None)
print("== revenue per tick, 40-tick windows")
rows = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 6410 ORDER BY tick", 2000)
by = {x["tick"]: x["rev"] for x in rows}
ts = sorted(by)
for a in range(ts[0], ts[-1] - 39, 40):
    b = max(t for t in ts if t <= a + 40)
    a2 = min(t for t in ts if t >= a)
    if b > a2:
        print(f"   T{a2}..T{b}: ${(by[b] - by[a2]) / (b - a2):,.0f}/tick")
print("== compute market, last 600 ticks (from the leaderboard of sellers is not available; using catalog now)")
cat = json.loads(urllib.request.urlopen("https://space-race.durableintel.com/v1/catalog", timeout=25).read().decode())
sec = cat["macro_economy"]["sectors"]["orbital_compute"]
print("   tick", cat["tick"], {k: (round(v, 2) if isinstance(v, float) else v) for k, v in sec.items() if not isinstance(v, (dict, list))})
for nid in ("leo_return", "leo_freeflyer"):
    n = next(x for x in cat["nodes"] if x["id"] == nid)
    print(f"   {nid}: risk {n['collision_risk_pct']:.1f}% debris {n['orbital_debris_t']:.1f} t | keys with 'band' or 'pass':", {k: v for k, v in n.items() if "band" in k or "pass" in k or "link" in k})
print("== tables that could show inventory or the P2P book")
for x in sql("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name", 80):
    print("   ", x.get("name") or x, end="")
print()
print("== bus health cycle (wear per tick)")
v = sql("SELECT tick, health FROM assembly_vitals WHERE assembly_id = 'asm-58306' AND health IS NOT NULL AND tick >= 6484 ORDER BY tick", 600)
prev = None
for x in v:
    if prev is not None and x["health"] > prev + 0.03:
        print("   repaired at T", x["tick"], "from", prev, "to", x["health"])
    prev = x["health"]
print("   latest:", v[-1] if v else None)

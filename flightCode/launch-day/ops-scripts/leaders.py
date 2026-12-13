import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
c = sql("SELECT * FROM leaderboard ORDER BY rowid DESC", 1)
print("leaderboard columns:", list(c[0].keys()) if c else None)
mx = sql("SELECT MAX(tick) AS t FROM leaderboard", 1)[0]["t"]
print("== top 12 at tick", mx)
for x in sql(f"SELECT * FROM leaderboard WHERE tick = {mx} AND rank <= 12 ORDER BY rank", 12):
    print("  ", {k: (round(v) if isinstance(v, float) else v) for k, v in x.items() if k not in ("tick", "fetched_at", "stream_epoch", "id")})
print("== how the leader got there (NEV every ~600 ticks)")
lead = sql(f"SELECT company_id FROM leaderboard WHERE tick = {mx} AND rank = 1", 1)[0]["company_id"]
for t in range(600, int(mx) + 1, 800):
    r = sql(f"SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = '{lead}' AND tick <= {t} ORDER BY tick DESC", 1)
    if r: print("  ", r[0])
print("== rare metals and zero-g world supply over the match (ticks with any supply)")
rows = sql("SELECT tick, body_json FROM macro_snapshots WHERE tick % 100 = 0 ORDER BY tick", 200)
for m in rows:
    try:
        secs = json.loads(m["body_json"])["macro_economy"]["sectors"]
    except Exception:
        continue
    rm, zg = secs["rare_metals"], secs["zero_g_manufacturing"]
    if rm["tick_world_supply"] > 0.01 or zg["tick_world_supply"] > 0.01:
        print(f"   T{m['tick']}: rare_metals supply {rm['tick_world_supply']:.2f} t at ${rm['clearing_price_usd']:,.0f} | zero_g supply {zg['tick_world_supply']:.2f} t at ${zg['clearing_price_usd']:,.0f}")
print("snapshots scanned:", len(rows))

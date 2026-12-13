import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
for t in (7000, 7400, 99999):
    m = sql(f"SELECT tick, body_json FROM macro_snapshots WHERE tick <= {t} ORDER BY tick DESC", 1)
    if m and m[0].get("body_json"):
        secs = json.loads(m[0]["body_json"])["macro_economy"]["sectors"]
        print(f"T{m[0]['tick']}:", " | ".join(f"{k} ${s['clearing_price_usd']:,.0f} (supply {s['tick_world_supply']:.1f} vs demand {s['demand_capacity']:.0f})" for k, s in secs.items()))
mt = sql("SELECT MAX(tick) AS t FROM book_top", 1)[0]["t"]
print("bids anywhere at tick", mt, ":", [(x["node_id"], x["commodity"], x["best_bid"], x["bid_qty"]) for x in sql(f"SELECT node_id, commodity, best_bid, bid_qty FROM book_top WHERE tick = {mt} AND best_bid IS NOT NULL", 30)])
print("our fills since 7500:", sql("SELECT tick, node_id, commodity, price, quantity, our_side FROM order_fills WHERE tick >= 7500 ORDER BY rowid DESC", 6))
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev, beamed_power_revenue_usd AS beam FROM telemetry_pulses WHERE tick >= 7860 ORDER BY tick", 400)
if len(r) > 2:
    print(f"revenue T{r[0]['tick']}..T{r[-1]['tick']}: ${(r[-1]['rev'] - r[0]['rev']) / max(1, r[-1]['tick'] - r[0]['tick']):,.0f}/tick")
print("leaderboard top 5 and us:")
mx = sql("SELECT MAX(tick) AS t FROM leaderboard", 1)[0]["t"]
for x in sql(f"SELECT rank, company_id, ROUND(nev) AS nev FROM leaderboard WHERE tick = {mx} AND (rank <= 5 OR company_id = 'co-36926' OR rank IN (20, 50, 80, 100, 110, 120)) ORDER BY rank", 14):
    print("  ", x)

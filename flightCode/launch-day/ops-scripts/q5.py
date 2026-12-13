import json, urllib.request
def sql(q, limit=200):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    except Exception as e:
        return [{"_error": str(e)[:160], "body": getattr(e, "read", lambda: b"")()[:300].decode("utf8", "replace")}]
    rows, cols = d.get("rows"), d.get("columns")
    return [dict(zip(cols, x)) for x in rows] if rows and cols and isinstance(rows[0], list) else (rows or [])
one = sql("SELECT * FROM leaderboard ORDER BY rowid DESC", 1)
print("leaderboard cols:", list(one[0].keys()) if one else one)
if one and "_error" not in one[0]:
    tcol = "tick" if "tick" in one[0] else None
    t = one[0].get(tcol)
    rows = sql(f"SELECT * FROM leaderboard WHERE {tcol} = {int(t)}", 200)
    def nev(x): return x.get("net_economic_value") or x.get("nev") or x.get("score") or 0
    rows.sort(key=nev, reverse=True)
    print("tick", t, "teams", len(rows))
    for i, x in enumerate(rows, 1):
        me = x.get("company_id") == "co-36926"
        if i <= 5 or me or i in (10, 20, 30, 40, 50, 60) or i >= len(rows) - 2:
            print(f"  {i:3d} {str(x.get('name'))[:34]:34s} NEV {nev(x):>14,.0f} assets {x.get('assembly_count')} offEarth {x.get('physical_off_earth_assets_value')}" + ("   <== us" if me else ""))
    vals = sorted(nev(x) for x in rows)
    import statistics
    print("median NEV", round(statistics.median(vals)), "| teams within 1% of 4.16M:", sum(1 for v in vals if 4.1e6 <= v <= 4.2e6), "| below us:", sum(1 for x in rows if nev(x) < next((nev(y) for y in rows if y.get("company_id") == "co-36926"), 0)))
for q in ("SELECT k, substr(v,1,300) AS v FROM kv WHERE k LIKE '%submi%' OR v LIKE '%submission_complete%'",):
    r = sql(q, 10)
    print("kv submission:", json.dumps(r)[:700])

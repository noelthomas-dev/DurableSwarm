import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def get(u):
    return json.loads(urllib.request.urlopen(u, timeout=15).read().decode())
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 7791 ORDER BY tick DESC, rowid DESC", 8):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:220])
print("== new bus temperature and health, every sample")
v = sql("SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = 'asm-92338' AND health IS NOT NULL ORDER BY tick", 400)
print("   ", " ".join(f"{x['tick']}:{x['bus_temp_k']:.0f}K" for x in v[-40:]))
print("   latest:", v[-1] if v else None)
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 7740 ORDER BY tick", 900)
by = {x["tick"]: x["rev"] for x in r}; ts = sorted(by)
def rate(a, b):
    a2 = min((t for t in ts if t >= a), default=None); b2 = max((t for t in ts if t <= b), default=None)
    return None if a2 is None or b2 is None or b2 <= a2 else round((by[b2] - by[a2]) / (b2 - a2))
print("revenue per tick: before launch T7740-7785:", rate(7740, 7785), "| T7795-7830:", rate(7795, 7830), "| T7830-now:", rate(7830, ts[-1]), "| last 20:", rate(ts[-1] - 20, ts[-1]), "(tick", ts[-1], ")")
st = get("http://127.0.0.1:8410/v1/status")
print("controller: tick", st.get("tick"), "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0), "| freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:40])
print("leaderboard:", sql("SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 1))
m = sql("SELECT tick, body_json FROM macro_snapshots ORDER BY tick DESC", 1)
if m and m[0].get("body_json"):
    s = json.loads(m[0]["body_json"])["macro_economy"]["sectors"]["orbital_compute"]
    print(f"   T{m[0]['tick']} compute price ${s['clearing_price_usd']:.1f} saturation {s['saturation_ratio']:.2f}")

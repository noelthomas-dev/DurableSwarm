import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=20).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
print("== our recent fills")
for f in sql("SELECT tick, node_id, commodity, price, quantity, our_side FROM order_fills ORDER BY rowid DESC", 6):
    print("  ", f)
c = sql("SELECT * FROM state_snapshots ORDER BY rowid DESC", 1)
print("== state_snapshots columns:", [k for k in c[0].keys()] if c else None)
if c:
    row = c[0]
    print("   latest snapshot tick:", row.get("tick"))
    body = None
    for k, v in row.items():
        if isinstance(v, str) and v.startswith("{"):
            body = json.loads(v); break
    if body:
        print("   top keys:", list(body.keys())[:30])
        bps = body.get("blueprints") or (body.get("company") or {}).get("blueprints") or []
        if isinstance(bps, dict):
            bps = list(bps.values())
        print("   blueprints in snapshot:", len(bps))
        for b in bps[-12:]:
            if isinstance(b, dict):
                print("     ", b.get("name") or b.get("id"), {k: b.get(k) for k in b.keys() if any(w in k for w in ("vacuum", "solar", "radiator", "mass", "cost", "buildable", "earth"))})
        inv = body.get("inventory") or body.get("inventories") or {}
        print("   inventory keys:", (list(inv.keys())[:12] if isinstance(inv, dict) else type(inv)))
        for node in ("leo_freeflyer", "leo_return", "earth_tanegashima"):
            if isinstance(inv, dict) and node in inv:
                print("     ", node, {k: round(v, 2) for k, v in inv[node].items() if isinstance(v, (int, float)) and v > 0.005})
        asm = body.get("assemblies") or []
        print("   assemblies:", [(a.get("id"), a.get("label") or a.get("name"), a.get("node_id") or a.get("location"), a.get("health")) for a in (asm if isinstance(asm, list) else list(asm.values()))][:8])
print("leaderboard:", sql("SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 1))
print("bus:", sql("SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = 'asm-64713' AND health IS NOT NULL ORDER BY tick DESC", 1))
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 7400 ORDER BY tick", 600)
if len(r) > 2:
    print(f"revenue T{r[0]['tick']}..T{r[-1]['tick']}: ${(r[-1]['rev'] - r[0]['rev']) / max(1, r[-1]['tick'] - r[0]['tick']):,.0f}/tick")
m = sql("SELECT tick, body_json FROM macro_snapshots ORDER BY tick DESC", 1)
if m and m[0].get("body_json"):
    secs = json.loads(m[0]["body_json"])["macro_economy"]["sectors"]
    for k in ("beamed_energy", "orbital_compute"):
        s = secs[k]; print(f"   T{m[0]['tick']} {k}: price ${s['clearing_price_usd']:.1f} saturation {s['saturation_ratio']:.2f} supply {s['tick_world_supply']:.1f}")

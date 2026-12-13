import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
def get(u):
    return json.loads(urllib.request.urlopen(u, timeout=20).read().decode())
st = get("http://127.0.0.1:8410/v1/status")
print("controller: tick", st.get("tick"), "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0), "| freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:40])
print("== bus health since T6600 (each change)")
v = sql("SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = 'asm-58306' AND health IS NOT NULL AND tick >= 6600 ORDER BY tick", 900)
prev = None; reps = 0
for x in v:
    if prev is not None and x["health"] > prev + 0.03:
        reps += 1; print("   REPAIRED at T", x["tick"], prev, "->", x["health"])
    prev = x["health"]
print("   repairs since T6600:", reps, "| lowest health:", min((x["health"] for x in v), default=None), "| latest:", v[-1] if v else None)
print("== our events since T6640")
for e in sql("SELECT tick, severity, category, message FROM events WHERE company_id = 'co-36926' AND tick >= 6640 ORDER BY tick DESC", 10):
    print("   T", e["tick"], e["severity"], e["category"], "|", str(e["message"])[:230])
print("== receipts since T6600")
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 6600 ORDER BY tick DESC", 8):
    print("   T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:200])
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 6600 ORDER BY tick", 900)
if len(r) > 2:
    print(f"== revenue T{r[0]['tick']}..T{r[-1]['tick']}: ${(r[-1]['rev'] - r[0]['rev']) / max(1, r[-1]['tick'] - r[0]['tick']):,.0f}/tick; total counter {r[-1]['rev']:,.0f}")
print("leaderboard:", sql("SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' ORDER BY tick DESC", 1))
m = sql("SELECT tick, body_json FROM macro_snapshots ORDER BY tick DESC", 1)
if m and m[0].get("body_json"):
    secs = json.loads(m[0]["body_json"])["macro_economy"]["sectors"]
    for k in ("beamed_energy", "orbital_compute"):
        s = secs[k]; print(f"   T{m[0]['tick']} {k}: price ${s['clearing_price_usd']:.1f}  saturation {s['saturation_ratio']:.2f}  supply {s['tick_world_supply']:.1f}  demand {s['demand_capacity']:.1f}")
print("== price history, every ~150 ticks")
for t in range(5800, 6900, 150):
    m = sql(f"SELECT tick, body_json FROM macro_snapshots WHERE tick <= {t} ORDER BY tick DESC", 1)
    if m and m[0].get("body_json"):
        secs = json.loads(m[0]["body_json"])["macro_economy"]["sectors"]
        print(f"   T{m[0]['tick']}: beam ${secs['beamed_energy']['clearing_price_usd']:.0f} (sat {secs['beamed_energy']['saturation_ratio']:.2f}, supply {secs['beamed_energy']['tick_world_supply']:.0f}) | compute ${secs['orbital_compute']['clearing_price_usd']:.0f} (sat {secs['orbital_compute']['saturation_ratio']:.2f}, supply {secs['orbital_compute']['tick_world_supply']:.0f})")
cat = get("https://space-race.durableintel.com/v1/catalog")
print("== candidate shells at tick", cat["tick"])
for n in cat["nodes"]:
    if n["id"] in ("leo_return", "leo_freeflyer", "sso_polar", "meo_ring", "geo_ring") or str(n.get("kind", "")).startswith("leo"):
        print("   ", n["id"], {k: (round(v, 1) if isinstance(v, float) else v) for k, v in n.items() if k in ("collision_risk_pct", "orbital_debris_t", "altitude_km", "inclination_deg", "kind", "parent_body", "sma_km", "dv_from_leo_ms", "beam_coupling", "eclipse_fraction")})
sp = [s for s in cat.get("earth_spaceports") or [] if "tanegashima" in json.dumps(s).lower()]
print("== our pad:", json.dumps(sp[0])[:700] if sp else None)

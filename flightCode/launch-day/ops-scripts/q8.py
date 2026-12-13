import json, urllib.request
def sql(q, limit=400):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    except Exception as e:
        return [{"_error": str(e)[:160], "body": getattr(e, "read", lambda: b"")()[:300].decode("utf8", "replace")}]
    rows, cols = d.get("rows"), d.get("columns")
    return [dict(zip(cols, x)) for x in rows] if rows and cols and isinstance(rows[0], list) else (rows or [])
print(f"{'tick':>6s} {'compute$':>9s} {'sat':>6s} {'supply':>8s} | {'beam$':>7s} {'sat':>6s} {'supply':>8s}")
for t in (1400, 1450, 1500, 1550, 1600, 2400, 3000, 3600, 4000, 4300, 4600, 4900, 5000):
    r = sql(f"SELECT tick, body_json FROM macro_snapshots WHERE tick >= {t} ORDER BY tick LIMIT 1", 1)
    if not r or "_error" in r[0]:
        print(t, r); continue
    b = json.loads(r[0]["body_json"])
    sec = (b.get("macro_economy") or b).get("sectors") or {}
    c, e = sec.get("orbital_compute") or {}, sec.get("beamed_energy") or {}
    print(f"{r[0]['tick']:6d} {c.get('clearing_price_usd', 0):9.1f} {c.get('saturation_ratio', 0):6.2f} {c.get('tick_world_supply', 0):8.1f} | {e.get('clearing_price_usd', 0):7.1f} {e.get('saturation_ratio', 0):6.2f} {e.get('tick_world_supply', 0):8.1f}")
print("== our fleet around tick 1500 (assembly_count, revenue per 20 ticks)")
prev = None
for x in sql("SELECT tick, assembly_count, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick BETWEEN 1380 AND 1660 AND tick % 20 < 2 ORDER BY tick", 40):
    if prev is None or x["tick"] - prev[0] >= 18:
        d = "" if prev is None else f"+{(float(x['rev'] or 0) - prev[1]) / (x['tick'] - prev[0]):7.1f}/tick"
        print("  tick", x["tick"], "assemblies", x.get("assembly_count"), "rev", round(float(x["rev"] or 0)), d)
        prev = (x["tick"], float(x["rev"] or 0))

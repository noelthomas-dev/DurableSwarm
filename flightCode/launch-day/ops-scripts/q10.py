import json, urllib.request
def get(u):
    try:
        return json.loads(urllib.request.urlopen(u, timeout=10).read().decode())
    except Exception as e:
        return {"_error": str(e)[:160]}
def sql(q, limit=60):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    except Exception as e:
        return [{"_error": str(e)[:160], "body": getattr(e, "read", lambda: b"")()[:240].decode("utf8", "replace")}]
    rows, cols = d.get("rows"), d.get("columns")
    return [dict(zip(cols, x)) for x in rows] if rows and cols and isinstance(rows[0], list) else (rows or [])
st = get("http://127.0.0.1:8410/v1/status")
print("tick", st.get("tick"), "cash", st.get("cash_usd"), "freeze", (st.get("launch_freeze") or {}).get("tick"))
one = sql("SELECT * FROM assembly_vitals ORDER BY rowid DESC", 1)
cols = list(one[0].keys()) if one else []
print("assembly_vitals cols:", cols)
tk = "tick" if "tick" in cols else None
idc = next((c for c in ("assembly_id", "asm_id", "id") if c in cols), None)
if tk and idc:
    rows = sql(f"SELECT * FROM assembly_vitals WHERE {idc} = 'asm-45170' ORDER BY {tk} DESC", 14)
    for x in reversed(rows):
        print("  ", json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in x.items() if v not in (None, "") and k not in ("body_json", "first_seen_at", "fetched_at", "stream_epoch", "seq")})[:420])
print("== revenue (telemetry pulses, last rows)")
for x in reversed(sql("SELECT tick, cash, orbital_compute_revenue_usd AS rev, assembly_count FROM telemetry_pulses ORDER BY tick DESC", 8)):
    print("  ", x)
print("== our events since tick 5340")
for x in sql("SELECT tick, severity, category, message FROM events WHERE tick >= 5340 AND company_id = 'co-36926' ORDER BY tick DESC", 14):
    print("  T", x.get("tick"), x.get("severity"), x.get("category"), "|", str(x.get("message"))[:260])
print("== controller timeline tail")
for r in [r for r in get("http://127.0.0.1:8410/v1/timeline").get("timeline", []) if "p2p1usd" not in str(r.get("msg"))][-8:]:
    print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), str(r.get("msg"))[:260])

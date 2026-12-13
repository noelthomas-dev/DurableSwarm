import json, urllib.request
def sql(q, limit=30):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    except Exception as e:
        return [{"_error": str(e)[:160], "body": getattr(e, "read", lambda: b"")()[:240].decode("utf8", "replace")}]
    rows, cols = d.get("rows"), d.get("columns")
    return [dict(zip(cols, x)) for x in rows] if rows and cols and isinstance(rows[0], list) else (rows or [])
one = sql("SELECT * FROM action_receipts ORDER BY rowid DESC", 1)
print("receipt cols:", list(one[0].keys()) if one else one)
for x in sql("SELECT * FROM action_receipts ORDER BY rowid DESC", 12):
    print("  ", json.dumps({k: (str(v)[:300] if isinstance(v, str) else v) for k, v in x.items() if v not in (None, "") and k not in ("body_json", "first_seen_at", "fetched_at", "stream_epoch", "seq", "idempotency_key")})[:420])
for x in sql("SELECT tick, health, bus_temp_k, power_ratio, has_fault, extra_json FROM assembly_vitals WHERE assembly_id = 'asm-45170' ORDER BY tick DESC", 3):
    print("vitals", {k: (str(v)[:600] if isinstance(v, str) else v) for k, v in x.items()})

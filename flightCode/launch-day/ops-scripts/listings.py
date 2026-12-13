import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    except Exception as e:
        return [{"error": str(e)[:160]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
c = sql("SELECT * FROM listings ORDER BY rowid DESC", 1)
print("listings columns:", list(c[0].keys()) if c else None)
for kw in ("PowerSat-M1", "bp-38544", "Mine11", "bp-61533", "landing GNC", "gnc-45956", "Debris Shield", "PowerSat-1L", "Heavy-3H"):
    for x in sql(f"SELECT * FROM listings WHERE CAST(body_json AS TEXT) LIKE '%{kw}%' OR title LIKE '%{kw}%' ORDER BY rowid DESC", 1):
        print(f"[{kw}]", json.dumps(x)[:520])
for kw in ("PowerSat-M1", "Debris Shield", "Heavy-3H"):
    for m in sql(f"SELECT tick, sender_name, sender_id, topic, body FROM comms WHERE body LIKE '%{kw}%' ORDER BY tick DESC", 1):
        print(f"MSG [{kw}] T{m.get('tick')} {m.get('sender_id')}: {str(m.get('body'))[:900]}")

import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
for t in ("macro_snapshots", "macro_curves", "book_top", "events"):
    r = sql(f"SELECT * FROM {t} ORDER BY rowid DESC", 1)
    print(f"== {t} columns:", list(r[0].keys()) if r else None)
    print("   sample:", json.dumps(r[0])[:420] if r else None)

import json, urllib.request, sys
def sql(q, limit=60):
    req = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        body = getattr(e, "read", lambda: b"")()
        return {"_error": str(e)[:200], "body": body[:300].decode("utf8", "replace") if body else ""}
def rows(d):
    if isinstance(d, dict):
        if "_error" in d: return [d]
        r, c = d.get("rows"), d.get("columns")
        if r and c and isinstance(r[0], list): return [dict(zip(c, x)) for x in r]
        return r or []
    return d
t = rows(sql("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') ORDER BY name", 300))
names = [x.get("name") for x in t if isinstance(x, dict)]
print("tables:", names)
for n in names:
    if n and any(w in n.lower() for w in ("rfp",)):
        cols = rows(sql(f"PRAGMA table_info({n})"))
        print("\n==", n, [c.get("name") for c in cols if isinstance(c, dict)])
        r = rows(sql(f"SELECT * FROM {n} ORDER BY rowid DESC", 12))
        for x in r:
            x = {k: (str(v)[:260] if isinstance(v, str) else v) for k, v in x.items() if k not in ("first_seen_at", "fetched_at")}
            print("  ", json.dumps(x)[:900])

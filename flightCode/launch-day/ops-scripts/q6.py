import json, urllib.request
def sql(q, limit=200):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    except Exception as e:
        return [{"_error": str(e)[:160], "body": getattr(e, "read", lambda: b"")()[:300].decode("utf8", "replace")}]
    rows, cols = d.get("rows"), d.get("columns")
    return [dict(zip(cols, x)) for x in rows] if rows and cols and isinstance(rows[0], list) else (rows or [])
def show(table, order="rowid DESC", n=12, where=""):
    r = sql(f"SELECT * FROM {table} {where} ORDER BY {order}", n)
    print(f"\n== {table}: {len(r)} rows shown; cols: {list(r[0].keys()) if r else []}")
    for x in r:
        x = {k: (str(v)[:230] if isinstance(v, str) else v) for k, v in x.items() if k not in ("first_seen_at", "fetched_at", "body_json", "extra_json") and v not in (None, "")}
        print("  ", json.dumps(x)[:620])
for t in ("public_utilities", "listings", "contracts", "consortiums"):
    c = sql(f"SELECT COUNT(*) AS n FROM {t}", 1)
    print(t, "count:", c)
show("public_utilities", n=10)
show("listings", n=14)
show("contracts", n=8)

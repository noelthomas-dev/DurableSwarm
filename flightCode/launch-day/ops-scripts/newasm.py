import json, re, sys, urllib.request
t0 = int(sys.argv[1])
r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": f"SELECT tick, summary FROM action_receipts WHERE tick >= {t0} AND summary LIKE 'deployed kit%' ORDER BY tick DESC", "params": [], "limit": 1}).encode(), headers={"Content-Type": "application/json"})
d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
rows = d.get("rows") or []
m = re.search(r"\((asm-\d+)\)", rows[0][1]) if rows else None
print(m.group(1) if m else "")

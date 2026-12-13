import json, urllib.request
def get(u, t=25):
    try:
        return json.loads(urllib.request.urlopen(u, timeout=t).read().decode())
    except Exception as e:
        return {"error": str(e)[:120]}
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    except Exception as e:
        return [{"error": str(e)[:160]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
print("comms rows:", sql("SELECT COUNT(*) AS n, MAX(tick) AS last FROM comms", 1))
for kw in ("thorium", "lunar", "Moon", "Mars", "asteroid", "GEO", "rare", "mining", "shipyard", "beam"):
    rows = sql(f"SELECT tick, sender_name, topic, body FROM comms WHERE body LIKE '%{kw}%' ORDER BY tick DESC", 2)
    for m in rows:
        if "error" in m: print("  ", kw, m); continue
        print(f"   [{kw}] T{m.get('tick')} {m.get('sender_name')} ({m.get('topic')}): {str(m.get('body'))[:260]}")
cat = get("https://space-race.durableintel.com/v1/catalog")
nodes = cat.get("nodes") or []
print("node fields:", sorted({k for n in nodes for k in n.keys()})[:40])
print("nodes beyond Earth orbit with any debris or risk (a sign of traffic):")
for n in sorted(nodes, key=lambda x: -(x.get("orbital_debris_t") or 0))[:14]:
    print("   ", n.get("id"), "| body", n.get("parent_body"), "| kind", n.get("kind"), "| debris", round(n.get("orbital_debris_t") or 0, 1), "t | risk", round(n.get("collision_risk_pct") or 0, 1))

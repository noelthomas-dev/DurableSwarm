import json, urllib.request
def get(u, t=10):
    try:
        return json.loads(urllib.request.urlopen(u, timeout=t).read().decode())
    except Exception as e:
        return {"error": str(e)[:120]}
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
cards = get("http://127.0.0.1:8300/api/cards?limit=40")
for c in (cards.get("cards") or []):
    if c.get("source_agent") == "competitor_intel":
        print("CARD", c.get("card_id"), "|", c.get("title"))
        print("   ", str(c.get("summary"))[:1100])
        break
c = sql("SELECT * FROM comms ORDER BY rowid DESC", 1)
print("comms columns:", list(c[0].keys()) if c else None)
print("== public messages that mention what teams are selling or where they operate")
for m in sql("SELECT tick, from_company, from_name, body FROM comms WHERE (body LIKE '%thorium%' OR body LIKE '%lunar%' OR body LIKE '%Moon%' OR body LIKE '%mars%' OR body LIKE '%asteroid%' OR body LIKE '%GEO%' OR body LIKE '%rare%' OR body LIKE '%mining%' OR body LIKE '%shipyard%') ORDER BY tick DESC", 10):
    print("   T", m.get("tick"), m.get("from_name") or m.get("from_company"), "|", str(m.get("body"))[:330])
print("== where the leaders' hardware is (public catalog: assemblies per node, if listed)")
cat = get("https://space-race.durableintel.com/v1/catalog", 25)
nodes = cat.get("nodes") or []
keys = sorted({k for n in nodes for k in n.keys()})
print("   node fields:", keys[:40])
rows = []
for n in nodes:
    cnt = n.get("assembly_count") or n.get("active_assemblies") or n.get("occupancy") or n.get("population")
    if cnt:
        rows.append((cnt, n.get("id"), n.get("parent_body"), round(n.get("orbital_debris_t") or 0, 1)))
for r in sorted(rows, reverse=True)[:14]:
    print("   ", r)

import json, subprocess, time, urllib.request, urllib.error
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
print("== event categories seen (all companies), last 1500 ticks")
for x in sql("SELECT category, COUNT(*) AS n FROM events WHERE tick >= 5500 GROUP BY category ORDER BY n DESC", 30):
    print("  ", x)
print("== events that mention a collision between craft")
for x in sql("SELECT tick, category, company_id, message FROM events WHERE tick >= 5000 AND (message LIKE '%collid%' OR message LIKE '%collision%' OR message LIKE '%conjunction%' OR message LIKE '%rammed%' OR message LIKE '%crash%') ORDER BY tick DESC", 12):
    print("   T", x["tick"], x["category"], x["company_id"], "|", str(x["message"])[:300])
print("== how our own craft died (events naming them)")
for x in sql("SELECT tick, category, message FROM events WHERE company_id = 'co-36926' AND tick >= 5300 AND (message LIKE '%shatter%' OR message LIKE '%destroyed%' OR message LIKE '%wreck%' OR message LIKE '%struck%' OR message LIKE '%lost%' OR message LIKE '%CATASTROPHIC%') ORDER BY tick DESC", 8):
    print("   T", x["tick"], x["category"], "|", str(x["message"])[:300])
cat = json.loads(urllib.request.urlopen("https://space-race.durableintel.com/v1/catalog", timeout=25).read().decode())
print("== recent impacts in the public catalog:", len(cat.get("recent_impacts") or []))
for i in (cat.get("recent_impacts") or [])[-6:]:
    print("   T", i.get("tick"), i.get("node_id"), i.get("kind"), "|", str(i.get("summary"))[:200], "| hit:", i.get("affected_assembly_id"), i.get("affected_company_id"))

import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    except Exception as e:
        return [{"error": str(e)[:120]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
mx = sql("SELECT MAX(last_seen_tick) AS t FROM listings", 1)[0]["t"]
print("listings last seen at tick", mx)
print("by kind (seen in the last 300 ticks):", sql(f"SELECT service_kind, COUNT(*) AS n FROM listings WHERE last_seen_tick >= {mx} - 300 GROUP BY service_kind", 12))
print("== rides and haulage on offer")
for x in sql(f"SELECT listing_id, company_name, service_kind, node_id, destination_node, unit_price, capacity, status, last_seen_tick, description FROM listings WHERE service_kind IN ('launch_rideshare', 'haulage') AND last_seen_tick >= {mx} - 300 ORDER BY unit_price", 14):
    print("  ", x.get("listing_id"), x.get("company_name"), "|", x.get("service_kind"), x.get("node_id"), "->", x.get("destination_node"), "| $", x.get("unit_price"), "cap", x.get("capacity"), x.get("status"), "|", str(x.get("description"))[:210])
print("== anything whose destination is beyond Earth orbit")
for x in sql(f"SELECT listing_id, company_name, service_kind, node_id, destination_node, unit_price, capacity, description FROM listings WHERE last_seen_tick >= {mx} - 300 AND (destination_node LIKE '%lunar%' OR destination_node LIKE '%llo%' OR destination_node LIKE '%mars%' OR destination_node LIKE '%eml%' OR node_id LIKE '%lunar%' OR node_id LIKE '%llo%' OR node_id LIKE '%mars%' OR description LIKE '%Moon%' OR description LIKE '%lunar%' OR description LIKE '%Mars%') ORDER BY unit_price", 10):
    print("  ", x.get("listing_id"), x.get("company_name"), "|", x.get("service_kind"), x.get("node_id"), "->", x.get("destination_node"), "| $", x.get("unit_price"), "cap", x.get("capacity"), "|", str(x.get("description"))[:230])
print("== recent public messages offering a ride")
for m in sql("SELECT tick, sender_name, sender_id, topic, body FROM comms WHERE tick >= 8200 AND (body LIKE '%rideshare%' OR body LIKE '%haul%' OR body LIKE '%deliver%' OR body LIKE '%carry%') ORDER BY tick DESC", 5):
    print("   T", m.get("tick"), m.get("sender_id"), "|", str(m.get("body"))[:300])

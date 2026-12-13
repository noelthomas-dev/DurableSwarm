import json, urllib.request
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
print("bus:", sql("SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = 'asm-58306' AND health IS NOT NULL ORDER BY tick DESC", 3))
mt = sql("SELECT MAX(tick) AS t FROM book_top", 1)[0]["t"]
print("book tick", mt)
for x in sql(f"SELECT tick, node_id, commodity, best_bid, bid_qty, best_ask, ask_qty, ask_orders FROM book_top WHERE tick >= {mt - 3} AND (commodity = 'avionics' OR node_id = 'leo_return') ORDER BY tick DESC, node_id", 40):
    print("  ", x)
print("avionics anywhere, latest per node:")
for x in sql(f"SELECT node_id, MAX(tick) AS tick, best_ask, ask_qty, best_bid, bid_qty FROM book_top WHERE commodity = 'avionics' AND tick >= {mt - 50} GROUP BY node_id", 30):
    print("  ", x)
for x in sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 6786 ORDER BY tick DESC", 6):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:200])

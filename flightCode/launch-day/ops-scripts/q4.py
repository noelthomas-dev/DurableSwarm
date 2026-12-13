import json, urllib.request
def sql(q, limit=400):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    except Exception as e:
        return [{"_error": str(e)[:160], "body": getattr(e, "read", lambda: b"")()[:300].decode("utf8", "replace")}]
    rows, cols = d.get("rows"), d.get("columns")
    return [dict(zip(cols, x)) for x in rows] if rows and cols and isinstance(rows[0], list) else (rows or [])
mx = sql("SELECT MAX(tick) AS t FROM book_top", 1)
t = mx[0].get("t") if mx and "_error" not in mx[0] else None
print("book_top latest tick:", t, mx if t is None else "")
rows = sql(f"SELECT node_id, commodity, best_bid, bid_qty, bid_orders, best_ask, ask_qty, ask_orders FROM book_top WHERE tick = {int(t)} ORDER BY node_id, commodity", 400) if t else []
print("rows at latest tick:", len(rows))
print(f"{'node':18s} {'commodity':24s} {'best_bid':>10s} {'bid_qty':>8s} {'bid$':>10s} | {'best_ask':>10s} {'ask_qty':>8s}")
tot = 0.0
for x in rows:
    if "_error" in x: print(x); break
    b, q = x.get("best_bid"), x.get("bid_qty") or 0
    n = (b or 0) * q
    tot += n
    print(f"{str(x.get('node_id')):18s} {str(x.get('commodity')):24s} {b if b is not None else '-':>10} {q:8.2f} {n:10,.0f} | {x.get('best_ask') if x.get('best_ask') is not None else '-':>10} {x.get('ask_qty') or 0:8.2f}")
print("total bid notional at best bids: $%s" % format(tot, ",.0f"))
o = sql("SELECT company_id, node_id, commodity, side, limit_price, quantity, expires_tick, last_seen_tick FROM orders_seen WHERE last_seen_tick >= %d ORDER BY side, limit_price * quantity DESC" % (int(t) - 5 if t else 0), 80)
print("live orders (last 5 ticks):", len(o))
seen = set()
for x in o:
    k = (x.get("company_id"), x.get("node_id"), x.get("commodity"), x.get("side"), x.get("limit_price"), x.get("quantity"))
    if k in seen: continue
    seen.add(k)
    print("  ", x.get("side"), x.get("node_id"), x.get("commodity"), "price", x.get("limit_price"), "qty", x.get("quantity"), "notional", round((x.get("limit_price") or 0) * (x.get("quantity") or 0)), "by", x.get("company_id"), "expires", x.get("expires_tick"))

import json, subprocess, time, urllib.request, urllib.error
BASE = "http://127.0.0.1:8410"
TOKEN = subprocess.run(["docker", "exec", "team-controller", "printenv", "CONTROLLER_HTTP_TOKEN"], capture_output=True, text=True).stdout.strip()
def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if method == "POST":
        h["Authorization"] = "Bearer " + TOKEN
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=12) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except ValueError:
            return e.code, {}
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
mt = sql("SELECT MAX(tick) AS t FROM book_top", 1)[0]["t"]
book = {x["commodity"]: x for x in sql(f"SELECT commodity, best_bid, bid_qty, best_ask, ask_qty, ask_orders FROM book_top WHERE tick = {mt} AND node_id = 'leo_freeflyer'", 20)}
print("book at leo_freeflyer, tick", mt, ":", {k: (v["best_ask"], v["ask_qty"]) for k, v in book.items()})
print("== repairs and purchases since the crash")
rows = sql("SELECT tick, ok, summary FROM action_receipts WHERE tick >= 8207 AND (summary LIKE '%robotic repair%' OR summary LIKE '%BUY%') ORDER BY tick", 400)
ok = [r for r in rows if r["ok"] and "restored" in r["summary"]]
import re
parts = sum(float(m.group(1)) for r in ok for m in [re.search(r"([0-9.]+)t parts", r["summary"])] if m)
print("   repairs done:", len(ok), "| parts used:", round(parts, 1), "t | failed repairs:", len([r for r in rows if not r["ok"]]), "| last failure:", next((r["summary"][:150] for r in reversed(rows) if not r["ok"]), None))
for f in sql("SELECT tick, commodity, price, quantity, our_side FROM order_fills WHERE tick >= 8207 ORDER BY rowid", 12):
    print("   fill:", f)
_, st = req("GET", "/v1/status"); tick = st.get("tick"); cash = float(st.get("cash_usd") or 0)
print("tick", tick, "cash", round(cash), "debt", round(st.get("credit_debt") or 0))
acts = []
need = 0.0
pa = book.get("structural_parts"); av = book.get("avionics"); si = book.get("silicon")
if pa and pa["best_ask"] and pa["best_ask"] <= 3300:
    q = min(6.0, float(pa["ask_qty"])); acts.append({"kind": "post_market_order", "node_id": "leo_freeflyer", "commodity": "structural_parts", "side": "buy", "limit_price": min(3300.0, round(pa["best_ask"] * 1.25, 0)), "quantity": round(q, 2), "ttl_ticks": 30}); need += q * min(3300.0, pa["best_ask"] * 1.25)
if av and av["best_ask"] and av["best_ask"] <= 14000:
    q = min(1.2, float(av["ask_qty"])); acts.append({"kind": "post_market_order", "node_id": "leo_freeflyer", "commodity": "avionics", "side": "buy", "limit_price": round(av["best_ask"] * 1.05, 0), "quantity": round(q, 2), "ttl_ticks": 30}); need += q * av["best_ask"] * 1.05
draw = max(0.0, round(need + 6000 - cash, -3))
if draw > 0:
    acts.insert(0, {"kind": "draw_credit", "amount": draw})
print("planned:", json.dumps(acts)[:500], "| est spend", round(need), "| draw", draw)
if acts and need > 0:
    plan = {"plan_id": f"restock-repairs-{tick}", "mission_id": "manual",
            "rationale": "The debris from the failed launch used up almost all repair stock in leo_freeflyer (1 t of parts and 0.04 t of avionics were left at ticks 8691 and 8722). Buy what is on the book there so the three satellites can be repaired to match end.",
            "approval": {"required": True, "approved_by": "user (via omp: keep the satellites alive; fully hands-off)", "approved_at_tick": tick},
            "steps": [{"step_name": "restock", "target_tick": None, "preconditions": [], "actions": acts, "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": round(need + 2000), "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
    code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:140])
    d = {}
    for _ in range(8):
        time.sleep(2.5)
        c, d = req("GET", "/v1/plans/" + plan["plan_id"])
        if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
    print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:600], "|", str(d.get("error") or "")[:200])
    time.sleep(8)
    for f in sql(f"SELECT tick, commodity, price, quantity, our_side FROM order_fills WHERE tick >= {int(tick)} ORDER BY rowid", 6):
        print("   new fill:", f)

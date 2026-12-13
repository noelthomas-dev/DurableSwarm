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
print("== NEV each side of the parts sale (tick 7507)")
for r in sql("SELECT tick, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' AND tick BETWEEN 7480 AND 7535 ORDER BY tick", 8):
    print("  ", r)
mt = sql("SELECT MAX(tick) AS t FROM book_top", 1)[0]["t"]
print("== books now (tick", mt, ")")
for x in sql(f"SELECT node_id, commodity, best_bid, bid_qty, best_ask, ask_qty FROM book_top WHERE tick = {mt} AND node_id IN ('leo_return', 'leo_freeflyer') ORDER BY node_id, commodity", 30):
    print("  ", x)
bids = {(x["node_id"], x["commodity"]): x for x in sql(f"SELECT node_id, commodity, best_bid, bid_qty FROM book_top WHERE tick = {mt} AND best_bid IS NOT NULL", 60)}
print("== every bid anywhere:", [(k, v["best_bid"], v["bid_qty"]) for k, v in bids.items()][:14])
_, st = req("GET", "/v1/status"); tick = st.get("tick")
acts = [{"kind": "post_market_order", "node_id": "leo_return", "commodity": "metals", "side": "sell", "limit_price": 480.0, "quantity": 65.0, "ttl_ticks": 1000},
        {"kind": "post_market_order", "node_id": "leo_freeflyer", "commodity": "metals", "side": "sell", "limit_price": 600.0, "quantity": 20.0, "ttl_ticks": 1000},
        {"kind": "post_market_order", "node_id": "leo_freeflyer", "commodity": "structural_parts", "side": "sell", "limit_price": 1900.0, "quantity": 7.0, "ttl_ticks": 1000}]
b = bids.get(("leo_return", "avionics"))
if b and (b["best_bid"] or 0) >= 20000:
    acts.append({"kind": "post_market_order", "node_id": "leo_return", "commodity": "avionics", "side": "sell", "limit_price": float(b["best_bid"]), "quantity": 0.07, "ttl_ticks": 50})
plan = {"plan_id": f"sell-surplus-{tick}", "mission_id": "manual",
        "rationale": "The parts sale at leo_return raised NEV by about $76k: orbital stock is valued low on the leaderboard and cash repays debt at 0.015% per tick. Offer the surplus metals and parts we cannot use; keep 6 t of parts and all avionics beside the live bus.",
        "approval": {"required": True, "approved_by": "user (via omp 00:19 UTC: find a way to make money; finance verdict: sell surplus, repay debt)", "approved_at_tick": tick},
        "steps": [{"step_name": "sell", "target_tick": None, "preconditions": [], "actions": acts, "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:140])
d = {}
for _ in range(8):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:700], "|", str(d.get("error") or "")[:200])

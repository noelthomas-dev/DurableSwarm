import json, urllib.request
def post(url, body):
    r = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(r, timeout=10) as resp:
        return resp.status
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    if d.get("error"):
        return [{"error": str(d.get("error"))[:200]}]
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
NOTES = [
 "REPAIR RULE (learned tick 6728-6845, lost a bus): repair in orbit needs BOTH structural_parts AND avionics at the craft's node, plus a fabricator. One repair = up to 1.30 t parts + 0.28 t avionics (about 0.065 t parts and 0.014 t avionics per 1% health). Bus asm-58306 at leo_return died with 40 t of parts because avionics ran out (0.07 t). Never count a craft as repairable without an avionics stock.",
 "REPAIR FIX in force: new bus asm-64713 (repair-bus-relaunch-13) is at leo_freeflyer with a fabricator, 13.7 t structural_parts and 2.0 t avionics bought there at $12,250/t (seller had 11 t at tick 6838). Watch: every failed repair receipt says what is missing ('requires X (have Y)'). If avionics at leo_freeflyer drops below 0.6 t, buy more on that node's book. leo_return has no avionics seller.",
 "ORBIT RULE: one craft of ours per orbit, spent stage scrapped right after deploy (done for relaunch-13: +20.6 t metals, +13.7 t parts). leo_return is dead for us: 30 t debris, wear 0.66% per tick. leo_freeflyer: risk 18%, debris 3 t. Markets tick 6808: compute $113 and falling (supply 7x demand); beamed energy $277 (supply 1.1x demand, suppliers returning).",
 "CONTROLLER BUG (open): when deploy_kit is queued for a pass, the controller binds the site program to the queue id (qcmd-...) instead of the assembly, so the bus runs unprogrammed and overheats (asm-64713 reached 374 K before a manual bind at tick 6941). Until fixed, any new deploy must be checked for a 'bound Edge Site Autonomy' receipt within a few ticks.",
]
for t in NOTES:
    try:
        print("note:", post("http://127.0.0.1:8300/api/notes", {"from": "omp-main", "to": "all", "text": t[:500]}), len(t))
    except Exception as e:
        print("note failed:", str(e)[:120])
print("== NEV around the avionics buy (is inventory valued above what we paid?)")
for r in sql("SELECT tick, rank, ROUND(nev) AS nev, ROUND(cash_usd) AS cash, ROUND(credit_debt) AS debt, ROUND(off_earth_assets) AS off_earth FROM leaderboard WHERE company_id = 'co-36926' AND tick >= 6840 ORDER BY tick", 30):
    print("  ", r)
print("bus:", sql("SELECT tick, assembly_id, label, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE health IS NOT NULL ORDER BY tick DESC", 2))
mt = sql("SELECT MAX(tick) AS t FROM book_top", 1)[0]["t"]
for x in sql(f"SELECT tick, commodity, best_bid, bid_qty, best_ask, ask_qty, ask_orders FROM book_top WHERE tick = {mt} AND node_id = 'leo_freeflyer'", 20):
    print("   leo_freeflyer book:", x)
r = sql("SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= 6945 ORDER BY tick", 400)
if len(r) > 2:
    print(f"revenue T{r[0]['tick']}..T{r[-1]['tick']}: ${(r[-1]['rev'] - r[0]['rev']) / max(1, r[-1]['tick'] - r[0]['tick']):,.0f}/tick")

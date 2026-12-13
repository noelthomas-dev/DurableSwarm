import json, urllib.request
rows = [json.loads(l) for l in open("/root/DurableSwarm/flightCode/launch-director/decisions.jsonl") if l.strip()]
ser = []
for r in rows:
    g = r.get("gates") or {}
    if r.get("order") == "launch-when-safe-1" and g.get("debris_t") is not None:
        ser.append((r.get("tick"), g.get("risk_pct"), g.get("debris_t"), g.get("impacts"), g.get("price_usd")))
print("leo_return as the director saw it (tick, risk %, debris t, impacts in 80 ticks, compute price):")
last = None
for s in ser:
    if last is None or s[0] - last >= 55:
        print("  ", s); last = s[0]
if ser:
    print("   latest", ser[-1])
cat = json.loads(urllib.request.urlopen("https://space-race.durableintel.com/v1/catalog", timeout=25).read().decode())
t = cat["tick"]
print("catalog tick", t, "| ticks left", 10080 - t)
for nid in ("leo_return", "leo_freeflyer", "meo_ring", "geo_ring"):
    n = next(x for x in cat["nodes"] if x["id"] == nid)
    imps = sorted(int(str(i.get("id")).split("-")[1]) for i in cat.get("recent_impacts") or [] if i.get("node_id") == nid)
    ago = (t - imps[-1]) if imps else None
    print("  %-14s risk %5.1f%%  debris %7.1f t  last impact %s ticks ago" % (nid, n["collision_risk_pct"], n["orbital_debris_t"], ago))
s = cat["macro_economy"]["sectors"]["orbital_compute"]
print("  compute price", round(s["clearing_price_usd"], 1), "saturation", round(s["saturation_ratio"], 2), "supply", round(s["tick_world_supply"], 1))
c = json.loads(urllib.request.urlopen("http://127.0.0.1:8410/v1/launch/conditions", timeout=10).read().decode())
print("controller: tick", c.get("tick"), "cash", c.get("cash_usd"), "| ready", (c.get("ready") or {}).get("mission"), "est", round((c.get("ready") or {}).get("est_cost_usd") or 0), "| can_confirm", c.get("can_confirm"))

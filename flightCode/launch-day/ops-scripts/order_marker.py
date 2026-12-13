import json, shutil, sys, time
p = "/root/DurableSwarm/flightCode/launch-director/standing_orders/launch-when-safe-1.json"
marker = sys.argv[1]
o = json.load(open(p))
shutil.copy2(p, p + ".bak-" + time.strftime("%H%M%S"))
o["require_controller_marker"] = marker
json.dump(o, open(p, "w"), indent=2)
print("order keys:", sorted(o.keys()))
print("armed/approved:", {k: o.get(k) for k in ("armed", "approved_by", "max_launches", "max_spend_usd", "allow_colocation", "require_controller_marker") if k in o})

import json, shutil, time
p = "/root/DurableSwarm/flightCode/launch-director/standing_orders/launch-when-safe-1.json"
o = json.load(open(p))
shutil.copy2(p, p + ".bak-" + time.strftime("%H%M%S"))
print("candidate_nodes before:", o.get("candidate_nodes"), "| max_switches", o.get("max_switches"))
o["candidate_nodes"] = ["leo_return"]
json.dump(o, open(p, "w"), indent=2)
print("candidate_nodes now:", o["candidate_nodes"])

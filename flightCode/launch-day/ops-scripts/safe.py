import json, re, subprocess, time, urllib.request
p = "/root/swarm-hackathon/team-sample/config/match.toml"
t = open(p).read()
head = ("# PAUSED 2026-12-12 22:27 UTC (omp session, on the user's instruction to protect cash): relaunch is off.\n"
        "# Why: the server refuses refined_rare and water_ice on Earth and at orbital hubs, so this factory cannot be fed,\n"
        "# and compute/beam kits are refused on Earth. ascent_v2 PASSED the paid flight stand at tick 4885 (orbit 190 x 261 km,\n"
        "# booster recovered). Keep ascent_script = flight_sw/ascent_v2.py: ascent_v1 crashes at T+0 on the live server.\n")
new, n = re.subn(r"(\[relaunch\]\nenabled = )true", r"\1false", t, count=1)
if n == 1 and not t.startswith("# PAUSED"):
    open(p, "w").write(head + new)
    print("match.toml: relaunch.enabled -> false (file only; the running controller is already held)")
else:
    print("match.toml not changed (n=%d)" % n)
def note(to, text):
    r = urllib.request.Request("http://127.0.0.1:8300/api/notes", data=json.dumps({"from": "launch-director", "to": to, "text": text[:500]}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=8).read().decode())
        print("note", d.get("id"), "->", to)
    except Exception as e:
        print("note failed:", str(e)[:120])
note("all", "Tick 4885: fixed ascent program ascent_v2 PASSED the paid flight stand on the real server (orbit 190 x 261 km, "
     "booster recovered, $2,000). Launch chain is on the fixed build. No launch is planned: Earth spot refuses refined_rare and "
     "water_ice, orbital hubs have no NPC market, nobody sells refined_rare P2P (bids 75k and 40k per t at leo_return unfilled), "
     "compute and beam kits are refused on Earth. Relaunch paused, freeze on, cash 859.7k.")
note("coordinator", "Standing question for market_analyst and contracts_scout: report any P2P ask for refined_rare or water_ice at an "
     "orbital node, any open RFP, or any bid set at one node worth more than 300k for goods Earth sells (silicon, avionics, "
     "structural_parts, propellant). Any of these would make a flight pay; nothing else does today.")

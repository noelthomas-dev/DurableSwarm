import json, urllib.request
def post_note(t, to="all"):
    r = urllib.request.Request("http://127.0.0.1:8300/api/notes", data=json.dumps({"from": "omp-main", "to": to, "text": t[:500]}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status
    except Exception as e:
        return str(e)[:80]
NOTES = [
 ("all", "GOAL SET BY THE USER (tick 9000): get a craft of ours to another world and win market share there. Compute and beamed power in low orbit are now the means, not the end. Every agent: when you report, say what your finding means for that goal. Hard limits today: $100k of credit left, debt $2.4M growing faster than income, and a launch costs about $245k, so no flight can be paid for until income exceeds interest or something sells."),
 ("all", "GOAL, WHAT IS KNOWN: an empty Starter upper stage can reach lunar_gateway or eml2_halo (about 3.7 km/s of 4.1 available); nothing with cargo can. Others are already there and sell the way in: PowerSat-M1 bp-38544 (flies itself leo_return to meo_ring, $2,500, licence proposed p2p-137596), mining rig bp-61533 ($5, proposed p2p-137597), lunar landing program gnc-45956 ($15,000), Heavy-3H rocket bp-43889. Ad Astra sells thorium $60,000/t and refined rare earths $40,000/t at llo_depot."),
 ("market_analyst", "For the goal: track the llo_depot book (thorium, refined_rare, zblan) and the rare_metals and zero_g sectors each heartbeat, and say when any price or supply moves. Those are the markets beyond low orbit."),
 ("competitor_intel", "For the goal: from public messages and listings, keep a list of which teams operate beyond low orbit (Moon, MEO, GEO, asteroids), what they sell, and at what price. Ad Astra, Astro Ridge, Kevin Swarm, Durable Dudes and BnL Mining are the ones known so far."),
 ("contracts_scout", "For the goal: watch for any haulage or rideshare that carries cargo beyond low orbit, any licence for a vehicle or satellite that leaves low orbit, and whether our two licence proposals (p2p-137596, p2p-137597) are accepted. Report each change."),
 ("coordinator", "For the goal: keep the three satellites alive, since their income is the only funding. When income exceeds interest or a sale brings in cash, the first step is one empty-stage flight to lunar_gateway from leo_return (recipe being written in research 28). Launches stay with the launch director and a person."),
]
for to, t in NOTES:
    print("note to", to, ":", post_note(t, to), len(t))

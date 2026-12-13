import json, subprocess, time, urllib.request, urllib.error
BASE = "http://127.0.0.1:8410"
def tok():
    return subprocess.run(["docker", "exec", "team-controller", "printenv", "CONTROLLER_HTTP_TOKEN"], capture_output=True, text=True).stdout.strip()
def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if method == "POST":
        h["Authorization"] = "Bearer " + tok()
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=12) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except ValueError:
            return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)[:80]}
def post_note(t):
    r = urllib.request.Request("http://127.0.0.1:8300/api/notes", data=json.dumps({"from": "omp-main", "to": "all", "text": t[:500]}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status
    except Exception as e:
        return str(e)[:80]
st = {}
for _ in range(25):
    code, st = req("GET", "/v1/status")
    if code == 200 and st.get("tick"): break
    time.sleep(2)
tick = st.get("tick")
print("controller up: tick", tick, "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0))
acts = [{"kind": "propose_p2p_contract", "counterparty_id": "co-36967", "duration_ticks": 600, "payment": 2500.0, "terms": {"kind": "blueprint_license", "blueprint_id": "bp-38544"}},
        {"kind": "propose_p2p_contract", "counterparty_id": "co-36910", "duration_ticks": 600, "payment": 5.0, "terms": {"kind": "blueprint_license", "blueprint_id": "bp-61533"}}]
plan = {"plan_id": f"buy-licences-{tick}", "mission_id": "manual",
        "rationale": "The user's goal is to operate beyond low orbit. Two other teams sell the entry designs at their published prices: Astro Ridge's PowerSat-M1 (flies itself from low orbit to meo_ring), $2,500, and BnL Mining's 11 t solar mining rig, $5. Propose both licences so the swarm owns the designs.",
        "approval": {"required": True, "approved_by": "user (via omp 01:13 UTC: the goal is other planets and new markets; fully hands-off)", "approved_at_tick": tick},
        "steps": [{"step_name": "licences", "target_tick": None, "preconditions": [], "actions": acts, "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 2600, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:200])
d = {}
for _ in range(8):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:600], "|", str(d.get("error") or "")[:240])
NOTES = [
 "MARKET INTEL from other teams' public messages: (1) Ad Astra co-36897 runs a lunar mine and sold thorium at $60,000/t and refined rare earths at $40,000/t in llo_depot (tick 6028). (2) Astro Ridge co-36967 licenses PowerSat-M1 bp-38544, a power satellite that flies itself from leo_return to meo_ring, for $2,500. (3) Kevin Swarm co-36919 licenses Heavy-3H bp-43889, 11 of 11 flights Earth to geo_ring with 15.6 to 17.6 t, and an Earth-buildable one-transmitter PowerSat-1L, 7.8 t, $128k.",
 "MARKET INTEL 2: Durable Dudes co-36982 sell, at prices valid to match end: a lunar landing program gnc-45956 for $15,000 (twin 21 of 21 landings at 12.6 t), a 'Debris Shield' site program edge-45273 for $15,000, and launches from an equatorial public pad for $750. BnL Mining co-36910 sells an 11.15 t solar mining rig design bp-61533 for $5 (unflown). Lesson: the way beyond low orbit can be licensed, not only built. We proposed licences for bp-38544 and bp-61533 at tick 8950.",
]
for t in NOTES:
    print("note:", post_note(t), len(t))

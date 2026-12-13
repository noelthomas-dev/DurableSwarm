import json, subprocess, urllib.request, urllib.error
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
def post_note(t):
    r = urllib.request.Request("http://127.0.0.1:8300/api/notes", data=json.dumps({"from": "omp-main", "to": "all", "text": t[:500]}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status
    except Exception as e:
        return str(e)[:80]
print("abort stuck mission:", req("POST", "/v1/clear/abort-relaunch-16", {"by": "omp-main: lifter and kit were destroyed at tick 8207"}))
_, st = req("GET", "/v1/status")
print("open missions:", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")], "| freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:50])
NOTES = [
 "LAUNCH LIMIT (learned by losing relaunch-16, tick 8207, about $470k): from Tanegashima into leo_freeflyer the rocket must turn 1.9 deg after reaching orbit, which needs 1.55 to 1.61 t of propellant. A 12.35 t payload has that; a 13.35 t payload arrived with 1.31 t once and was destroyed ('PLANE-CHANGE FUEL EXHAUSTED'). Never fly more than 12.35 t to leo_freeflyer. The preflight margin figure does not model this turn.",
 "REPAIR NEWS (tick 8274): the repair bus asm-64713's fabricator repairs its neighbours in the same orbit. Receipts: 'robotic repair restored asm-103858 to 100% (+6%, 0.30t parts)' and the same for asm-92338. Stock at leo_freeflyer: about 40 t structural parts and 6 t avionics. Keep the repair bus alive above all: without it the two compute buses cannot be repaired.",
 "FLEET (tick 8285): three craft in leo_freeflyer. asm-64713 repair bus (v4), asm-92338 two-cluster bus (v6, 2 radiators, 301 K), asm-103858 two-cluster bus (v6, 3 radiators, 266 K). The failed launch left 39.5 t of debris there, now 27 t and falling; wear about 0.4% per tick, repairs are keeping up. v6 = v4 with a steady duty target for two-cluster kits; v4 on a two-cluster, two-radiator bus oscillates and earns almost nothing.",
 "MONEY (tick 8285): debt $2.31M of the $2.5M limit, no credit for another launch, launch freeze on after the failure. Income about $240 to $420 per tick against $345 of interest. Finance verdict stands: no launch, repay debt from cash, do not stockpile.",
]
for t in NOTES:
    print("note:", post_note(t), len(t))

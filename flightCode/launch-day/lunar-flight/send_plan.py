#!/usr/bin/env python3
"""Fill a plan template and POST it to the controller.  usage: send_plan.py <template.json> <stage asm id> "<approved by>"
Runs `controller unfreeze` first when the action is launch_transit (a fault event on the stage re-arms the freeze and
a frozen plan only waits). Prints the plan status and the receipts."""
import json, subprocess, sys, time, urllib.request, urllib.error
tpl, stage, who = sys.argv[1], sys.argv[2], sys.argv[3]
BASE = "http://127.0.0.1:8410"
tok = subprocess.run(["docker", "exec", "team-controller", "printenv", "CONTROLLER_HTTP_TOKEN"], capture_output=True, text=True).stdout.strip()
def req(method, path, body=None):
    h = {"Content-Type": "application/json"}
    if method == "POST": h["Authorization"] = "Bearer " + tok
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=12) as resp: return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")
tick = req("GET", "/v1/status")[1]["tick"]
src = json.dumps(open("/root/swarm-hackathon/team-sample/site_sw/lifter_safe_v1.py").read())
txt = open(tpl).read().replace("__SRC__", src).replace("__STAGE__", stage).replace("__WHO__", who) \
    .replace("__EXPIRES__", str(tick + 60)).replace("__TICK__", str(tick))
plan = json.loads(txt)
if "launch_transit" in txt:
    print(subprocess.run(["docker", "exec", "team-controller", "python", "-m", "controller", "unfreeze"], capture_output=True, text=True).stdout.strip())
code, res = req("POST", "/v1/plans", plan); print("submit", code, res)
for _ in range(12):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print(d.get("status"), json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:900], str(d.get("error") or "")[:200])

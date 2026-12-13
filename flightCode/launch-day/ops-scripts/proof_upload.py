import json, subprocess, sys, time, urllib.request, urllib.error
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
st = {}
for _ in range(30):
    code, st = req("GET", "/v1/status")
    if code == 200 and st.get("tick"):
        break
    time.sleep(2)
tick = st.get("tick")
print("controller up: tick", tick, "cash", st.get("cash_usd"), "debt", st.get("credit_debt"), "| freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:40],
      "| missions", len(st.get("missions") or []), "| open", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")])
src = open("/root/swarm-hackathon/team-sample/site_sw/site_fdir_v4.py").read()
name = "site-4fce2860-relaunch-12-a0"
plan = {"plan_id": f"proof-site-upload-{tick}", "mission_id": "manual",
        "rationale": "Prove on the real server that the site program uploads under the new per-mission name form before the third launch. Costs nothing.",
        "approval": {"required": True, "approved_by": "user (via omp, third launch approved 23:24 UTC)", "approved_at_tick": tick},
        "steps": [{"step_name": "upload", "target_tick": None, "preconditions": [], "actions": [{"kind": "upload_site_autonomy", "name": name, "source": src}],
                   "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:200])
d = {}
for _ in range(14):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:500], "|", str(d.get("error") or "")[:200])

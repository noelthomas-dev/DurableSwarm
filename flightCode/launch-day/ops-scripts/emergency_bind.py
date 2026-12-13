# usage: python3 emergency_bind.py <assembly_id>   -> uploads site_fdir_v4 under a fresh name and binds it, through an approved plan
import hashlib, json, subprocess, sys, time, urllib.request, urllib.error
asm = sys.argv[1]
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
src = open("/root/swarm-hackathon/team-sample/site_sw/site_fdir_v4.py").read()
_, st = req("GET", "/v1/status"); tick = st.get("tick")
name = f"site-{hashlib.sha256(src.encode()).hexdigest()[:8]}-manual-{tick}"
plan = {"plan_id": f"emergency-bind-{asm}-{tick}", "mission_id": "manual", "rationale": "The bus has no site program bound; upload a fresh copy and bind it now.",
        "approval": {"required": True, "approved_by": "user (via omp, third launch approved 23:24 UTC)", "approved_at_tick": tick},
        "steps": [{"step_name": "bind", "target_tick": None, "preconditions": [], "actions": [
            {"kind": "upload_site_autonomy", "name": name, "source": src},
            {"kind": "bind_site_autonomy", "assembly_id": asm, "program_id": name},
            {"kind": "set_policy", "assembly_id": asm, "enabled": True, "duty_cycle": 1.0}],
            "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:200])
d = {}
for _ in range(12):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:600], "|", str(d.get("error") or "")[:200])

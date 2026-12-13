import hashlib, json, subprocess, sys, time, urllib.request, urllib.error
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
def sql(q, limit=12):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
    return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
ASM = sys.argv[1] if len(sys.argv) > 1 else "asm-92338"
src = open("/tmp/research-23/site_fdir_v6.py").read()
sha = hashlib.sha256(src.encode()).hexdigest()
print("v6 sha256", sha[:16], "bytes", len(src.encode()))
if not sha.startswith("650544a39b1fc357"):
    print("STOP: file is not the v6 that was tested"); sys.exit(3)
_, st = req("GET", "/v1/status"); tick = st.get("tick")
name = f"site-v6-{sha[:8]}-{tick}"
plan = {"plan_id": f"bind-v6-{ASM}-{tick}", "mission_id": "manual",
        "rationale": "The two-cluster bus runs at about 6% duty because v4's rate-led temperature trip switches it off every other tick. v6 holds a steady duty for this kit and keeps every v4 protection; tested beside v4 in the twin on the two-cluster rig. Rollback: rebind site-4fce2860-relaunch-14-a1.",
        "approval": {"required": True, "approved_by": "user (via omp 00:27 UTC: revenue over debt; fully hands-off)", "approved_at_tick": tick},
        "steps": [{"step_name": "bind", "target_tick": None, "preconditions": [], "actions": [
            {"kind": "upload_site_autonomy", "name": name, "source": src},
            {"kind": "bind_site_autonomy", "assembly_id": ASM, "program_id": name}],
            "confirm": {"packet": "action_receipt", "ok": True}}],
        "spend_cap_usd": 100, "abort_if": ["any step receipt ok=false twice"], "expires_tick": tick + 100}
code, res = req("POST", "/v1/plans", plan); print("submit:", code, json.dumps(res)[:160])
d = {}
for _ in range(10):
    time.sleep(2.5)
    c, d = req("GET", "/v1/plans/" + plan["plan_id"])
    if d.get("status") in ("done", "failed", "aborted", "expired", "rejected"): break
print("plan:", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:500], "|", str(d.get("error") or "")[:200])
t0 = tick
for i in range(9):
    time.sleep(9)
    v = sql(f"SELECT tick, health, bus_temp_k, power_ratio, has_fault FROM assembly_vitals WHERE assembly_id = '{ASM}' AND health IS NOT NULL AND tick >= {t0} ORDER BY tick", 200)
    p = sql(f"SELECT tick, orbital_compute_revenue_usd AS rev FROM telemetry_pulses WHERE tick >= {t0} ORDER BY tick", 300)
    rate = (p[-1]["rev"] - p[0]["rev"]) / max(1, p[-1]["tick"] - p[0]["tick"]) if len(p) > 1 else None
    last = (p[-1]["rev"] - p[-6]["rev"]) / max(1, p[-1]["tick"] - p[-6]["tick"]) if len(p) > 6 else None
    print(f"  tick {v[-1]['tick'] if v else None}: temps", " ".join(f"{x['bus_temp_k']:.0f}" for x in v[-10:]), "| power", v[-1]["power_ratio"] if v else None, "fault", v[-1]["has_fault"] if v else None, "health", v[-1]["health"] if v else None, "| revenue since bind", None if rate is None else round(rate), "last 5 ticks", None if last is None else round(last))
for x in sql(f"SELECT tick, ok, summary FROM action_receipts WHERE tick >= {int(t0)} ORDER BY tick DESC", 5):
    print("   receipt T", x["tick"], "ok" if x["ok"] else "FAIL", "|", str(x["summary"])[:200])

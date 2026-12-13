import json, subprocess, time, urllib.request, urllib.error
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
print("abort lunar mission:", req("POST", "/v1/clear/abort-relaunch-17", {"by": "omp-main: match ended at tick 10080 before the flight was funded"}))
time.sleep(4)
_, st = req("GET", "/v1/status")
print("open missions:", [(m.get("id"), m.get("state")) for m in st.get("missions") or [] if m.get("state") not in ("DONE", "FAILED")])
for pid in ("draw-for-lunar-flight-10080",):
    c, d = req("GET", "/v1/plans/" + pid)
    print("plan", pid, "->", d.get("status"), "|", json.dumps([(r.get("ok"), r.get("summary")) for s in d.get("steps") or [] for r in s.get("receipts") or []])[:300], "|", str(d.get("error") or "")[:200])
    for path in (f"/v1/plans/{pid}/cancel", f"/v1/plans/{pid}/abort"):
        c2, d2 = req("POST", path, {"by": "omp-main: match is over"})
        print("  ", path, "->", c2, json.dumps(d2)[:120])
        if c2 == 200: break

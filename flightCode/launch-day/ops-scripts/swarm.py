import json, subprocess, time, urllib.request
def get(u, t=10):
    try:
        return json.loads(urllib.request.urlopen(u, timeout=t).read().decode())
    except Exception as e:
        return {"error": str(e)[:120]}
print("agent-ops health:", json.dumps(get("http://127.0.0.1:8300/api/health"))[:300])
st = get("http://127.0.0.1:8300/api/status")
if isinstance(st, dict):
    print("agent-ops status keys:", list(st.keys())[:30])
    for k in ("provider", "model", "tick", "budget", "spend", "paused", "autonomous", "running"):
        if k in st:
            print("  ", k, "=", json.dumps(st[k])[:300])
    ags = st.get("agents") or st.get("roles") or []
    if isinstance(ags, dict):
        ags = [dict(v, name=k) if isinstance(v, dict) else {"name": k, "value": v} for k, v in ags.items()]
    for a in ags[:12]:
        if isinstance(a, dict):
            print("   agent:", json.dumps({k: a.get(k) for k in a.keys() if k in ("name", "id", "role", "state", "status", "enabled", "last_run_tick", "last_run_at", "last_run", "runs", "cost_usd", "spend_usd", "last_error", "next_run_tick")})[:330])
for path in ("/api/runs?limit=8", "/api/agents", "/api/cards?limit=5"):
    d = get("http://127.0.0.1:8300" + path)
    s = json.dumps(d)
    print(path, "->", s[:900])
notes = get("http://127.0.0.1:8300/api/notes?limit=40")
if isinstance(notes, list):
    by = {}
    for n in notes:
        by[n.get("from_agent")] = by.get(n.get("from_agent"), 0) + 1
    print("last 40 notes by sender:", by)
    print("newest note tick:", notes[0].get("tick") if notes else None, "| delivered to:", sorted({k for n in notes for k in (n.get("delivered") or {}).keys()}))
c = get("http://127.0.0.1:8410/v1/status")
print("controller tick:", c.get("tick"))
mc = get("http://127.0.0.1:8200/api/health")
print("mission-control health:", json.dumps(mc)[:200])

import json, urllib.request
def get(u):
    return json.loads(urllib.request.urlopen(u, timeout=15).read().decode())
c = get("http://127.0.0.1:8410/v1/launch/conditions"); r = c.get("ready") or {}
print("tick", c.get("tick"), "| ready", r.get("mission"), "| can_confirm", c.get("can_confirm"), "| est", round(r.get("est_cost_usd") or 0), "| modules", r.get("modules"))
print("failing checks:", "; ".join(f"{k.get('name')}: {k.get('detail')}" for k in c.get("checks") or [] if not k.get("ok"))[:400])
print("blocked:", json.dumps(c.get("blocked"))[:300])
st = get("http://127.0.0.1:8410/v1/status")
ms = st.get("missions") or []
print("missions:", len(ms), [(m.get("id"), m.get("state")) for m in ms[-4:]], "| cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0), "| freeze", ((st.get("launch_freeze") or {}).get("why") or "none")[:40])
tl = get("http://127.0.0.1:8410/v1/timeline").get("timeline", [])
for row in [x for x in tl if "relaunch" in str(x.get("msg")) and ("skip" in str(x.get("msg")) or "max" in str(x.get("msg")) or "paused" in str(x.get("msg")))][-4:]:
    print("  T", row.get("tick"), row.get("kind"), str(row.get("msg"))[:240])

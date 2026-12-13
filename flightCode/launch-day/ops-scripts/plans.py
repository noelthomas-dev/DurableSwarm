import json, urllib.request
def get(u, t=10):
    try:
        return json.loads(urllib.request.urlopen(u, timeout=t).read().decode())
    except Exception as e:
        return {"error": str(e)[:120]}
for path in ("/api/plans?limit=6", "/api/plans"):
    d = get("http://127.0.0.1:8300" + path)
    plans = d.get("plans") if isinstance(d, dict) else d
    if isinstance(plans, list) and plans:
        print(path, ":", len(plans), "plans")
        for p in plans[:6]:
            acts = [a.get("kind") for s in (p.get("steps") or []) for a in (s.get("actions") or [])]
            print("  ", p.get("plan_id"), "| created", p.get("created_tick"), "| status", p.get("status"), "| class", p.get("approval_class") or p.get("policy_class"), "| approved_by", str(p.get("approved_by") or (p.get("approval") or {}).get("approved_by"))[:40], "| actions", acts[:8], "|", str(p.get("title") or p.get("rationale"))[:200])
        break
    else:
        print(path, "->", json.dumps(d)[:200])
st = get("http://127.0.0.1:8300/api/status")
memo = st.get("coordinator_memo") if isinstance(st, dict) else None
print("coordinator memo:", json.dumps(memo)[:900])
cards = get("http://127.0.0.1:8300/api/cards?limit=12")
for c in (cards.get("cards") or [])[:8]:
    print("  card", c.get("card_id"), "|", c.get("source_agent"), "|", c.get("status"), "|", str(c.get("title"))[:170])
tl = get("http://127.0.0.1:8410/v1/timeline").get("timeline", [])
print("== controller timeline since tick 8300 (not sensor noise)")
for row in [x for x in tl if (x.get("tick") or 0) >= 8300 and x.get("kind") not in ("event",)][-12:]:
    print("   T", row.get("tick"), row.get("kind"), str(row.get("msg"))[:230])

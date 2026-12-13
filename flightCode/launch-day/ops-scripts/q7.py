import json, urllib.request
def get(u):
    try:
        return json.loads(urllib.request.urlopen(u, timeout=10).read().decode())
    except Exception as e:
        return {"_error": str(e)[:160]}
def sql(q, limit=400):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
    except Exception as e:
        return [{"_error": str(e)[:160], "body": getattr(e, "read", lambda: b"")()[:300].decode("utf8", "replace")}]
    rows, cols = d.get("rows"), d.get("columns")
    return [dict(zip(cols, x)) for x in rows] if rows and cols and isinstance(rows[0], list) else (rows or [])
print("== what the six earlier payload flights carried")
for mid in ("relaunch-1", "relaunch-3", "relaunch-6"):
    m = get("http://127.0.0.1:8410/v1/missions/" + mid)
    d = m.get("data") or {}
    print(" ", mid, m.get("state"), "| modules", d.get("payload_modules"), "| bp", d.get("payload_bp"), "| kit", d.get("kit_label"), "| asm", d.get("payload_asm"),
          "| programs", d.get("programs"), "| dest", d.get("destination"), "| az", d.get("azimuth_deg"), "| start", d.get("start_tick"), "| summary", str(d.get("payload_bp_summary"))[:260])
tl = get("http://127.0.0.1:8410/v1/timeline").get("timeline", [])
for r in tl:
    m = str(r.get("msg"))
    if ("relaunch-6" in m or "relaunch-1:" in m) and r.get("kind") in ("payload", "submit", "mission") and any(w in m for w in ("kit", "built", "deploy", "site", "DONE", "registered")):
        print("  T", r.get("tick"), round(r.get("cash") or 0), r.get("kind"), m[:230])
print("== our revenue history (telemetry pulses)")
one = sql("SELECT * FROM telemetry_pulses ORDER BY tick DESC", 1)
print("cols:", list(one[0].keys()) if one else one)
if one and "_error" not in one[0]:
    cols = one[0].keys()
    rc = [c for c in cols if "revenue" in c]
    print("revenue cols:", rc)
    if rc:
        q = "SELECT tick, " + ", ".join(rc) + (", in_transit_count" if "in_transit_count" in cols else "") + " FROM telemetry_pulses WHERE tick % 100 < 2 AND tick <= 2000 ORDER BY tick"
        prev = None
        for x in sql(q, 60):
            tot = sum(float(x.get(c) or 0) for c in rc)
            d = "" if prev is None or x["tick"] == prev[0] else f"  +{(tot - prev[1]) / (x['tick'] - prev[0]):8.1f}/tick"
            if prev is None or x["tick"] - prev[0] >= 90:
                print("  tick", x["tick"], "revenue_total", round(tot), d)
                prev = (x["tick"], tot)
print("== compute price then and now (macro_snapshots)")
s = sql("SELECT * FROM macro_snapshots ORDER BY tick DESC", 1)
print("macro cols:", list(s[0].keys()) if s else s)

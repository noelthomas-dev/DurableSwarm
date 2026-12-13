import json, subprocess, time, urllib.request, urllib.error
BASE = "http://127.0.0.1:8410"
LOG = "/tmp/research-27/watch.log"
WHO = "user (via omp 01:27 UTC: go to the moon)"
def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    open(LOG, "a").write(line + "\n")
def get(path):
    try:
        return json.loads(urllib.request.urlopen(BASE + path, timeout=10).read().decode())
    except Exception as e:
        return {"error": str(e)[:80]}
def sql(q, limit=20):
    r = urllib.request.Request("http://127.0.0.1:8200/api/sql", data=json.dumps({"sql": q, "params": [], "limit": limit}).encode(), headers={"Content-Type": "application/json"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=12).read().decode())
        return [dict(zip(d["columns"], x)) for x in d.get("rows") or []]
    except Exception as e:
        return []
def send(tpl, stage):
    p = subprocess.run(["python3", "/tmp/research-27/send_plan.py", "/tmp/research-27/" + tpl, stage, WHO], capture_output=True, text=True, timeout=90)
    out = (p.stdout + p.stderr).strip()
    log("SENT", tpl, "->", out[-900:])
    return out
last_state, stage, sent_tick, tried = None, None, None, []
log("watcher started")
while True:
    st = get("/v1/status"); tick = st.get("tick") or 0
    if tick >= 10075:
        log("match end reached"); break
    m = get("/v1/missions/relaunch-17")
    state = m.get("state")
    if state != last_state:
        log("tick", tick, "mission state", state, "cash", round(st.get("cash_usd") or 0), "debt", round(st.get("credit_debt") or 0))
        last_state = state
    if state == "FAILED" and not tried:
        log("mission FAILED: stopping"); break
    if state == "DONE" and not tried:
        stage = m.get("assembly_id") or (m.get("data") or {}).get("assembly_id")
        log("mission DONE at tick", tick, "stage", stage)
        if not stage:
            log("no stage id: stopping"); break
        sent_tick = tick
        out = send("lunar-gateway.json", stage); tried.append("gateway")
    if tried and sent_tick:
        rows = sql(f"SELECT tick, ok, summary FROM action_receipts WHERE tick >= {int(sent_tick)} ORDER BY tick, rowid", 40)
        txt = " || ".join(f"T{r['tick']} {'ok' if r['ok'] else 'FAIL'} {str(r['summary'])[:260]}" for r in rows)
        ev = sql(f"SELECT tick, category, message FROM events WHERE company_id = 'co-36926' AND tick >= {int(sent_tick)} AND (message LIKE '%lunar%' OR message LIKE '%eml2%' OR message LIKE '%transit%' OR message LIKE '%{stage}%') ORDER BY tick", 12)
        etxt = " || ".join(f"T{e['tick']} {e['category']} {str(e['message'])[:260]}" for e in ev)
        if not hasattr(log, "seen") or log.seen != (txt, etxt):
            log.seen = (txt, etxt); log("RECEIPTS:", txt[-1400:]); log("EVENTS:", etxt[-1400:])
        fails = [r for r in rows if not r["ok"]]
        if fails and "eml2" not in tried:
            f = str(fails[-1]["summary"]).lower()
            if "software" in f or "program" in f:
                log("refusal names software: stopping for a person"); break
            log("gateway refused, trying eml2")
            sent_tick = tick; send("lunar-eml2.json", stage); tried.append("eml2")
        elif len(fails) >= 1 and "eml2" in tried and "keepalive" not in tried and any(not r["ok"] for r in rows):
            log("eml2 refused too: binding keep-alive program; a person decides whether to scrap")
            send("stage-keepalive.json", stage); tried.append("keepalive")
    time.sleep(3)

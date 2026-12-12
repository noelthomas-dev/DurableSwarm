import json, time, urllib.request, sys

def q(sql, limit=200):
    r = urllib.request.Request("http://localhost:8200/api/sql", data=json.dumps({"sql": sql, "limit": limit}).encode(),
                               headers={"content-type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=5))["rows"]

EVERY = int(sys.argv[1]) if len(sys.argv) > 1 else 8
last_tick = 0
last_rcpt = q("select max(tick) from action_receipts")[0][0] or 0
last_evt = q("select max(tick) from events")[0][0] or 0
prev_nev = None
while True:
    try:
        t, cash, rev, wx = q("select tick, cash, orbital_compute_revenue_usd, wx_clearance from telemetry_pulses order by tick desc limit 1")[0]
        for rt, ok, s in q("select tick, ok, substr(summary,1,110) from action_receipts where tick>%d order by tick" % last_rcpt):
            print("DB RECEIPT t%s %s %s" % (rt, "ok" if ok else "FAIL", s), flush=True)
            last_rcpt = max(last_rcpt, rt)
        for et, m in q("select tick, substr(message,1,130) from events where tick>%d and (message like '%%destroy%%' "
                       "or message like '%%wreck%%' or message like '%%meltdown at%%' or message like '%%lost %%' "
                       "or severity in ('critical','error')) order by tick" % last_evt):
            print("DB ALERT t%s %s" % (et, m), flush=True)
        last_evt = max(last_evt, q("select max(tick) from events")[0][0] or 0)
        if t - last_tick >= EVERY:
            w = q("select net_economic_value, physical_off_earth_assets_value from whoami order by fetched_at desc limit 1")[0]
            v = q("select label, health, bus_temp_k from assembly_vitals where tick=(select max(tick) from assembly_vitals)")
            bus = " ".join("B%s:%.2f" % (l.split("-")[-1], h) for l, h, k in sorted(v) if l and "compute-bus" in l)
            lif = " ".join("L%s:%.2f" % (l.split("-")[1] if l.startswith("relaunch") else "S", h)
                           for l, h, k in sorted(v) if l and "lifter" in l.lower())
            d = "" if prev_nev is None else " (%+.0f)" % (w[0] - prev_nev)
            print("DB t%s cash $%.0f | NEV $%.0f%s | assets $%.0f | rev $%.0f | wx %s | %s | %s"
                  % (t, cash, w[0], d, w[1], rev, wx, bus, lif), flush=True)
            prev_nev = w[0]
            last_tick = t
    except Exception as e:
        print("DB stream error: %s" % e, flush=True)
    time.sleep(3)

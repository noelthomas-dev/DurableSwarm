import sys
sys.path.insert(0, "/root/swarm-hackathon/ops-console/onboard"); sys.path.insert(0, "/root/swarm-hackathon/.local/manual/ts-realvm")
import twin
V2 = open("/root/swarm-hackathon/.local/manual/site_fdir_v2.py").read()
V3 = open("/root/swarm-hackathon/.local/manual/site_fdir_v3.py").read()
ok = True
for sc in twin.STAND_SCENARIOS + ["comms_loss", "flare_blackout"]:
    r = {}
    for n, src in (("v2", V2), ("v3", V3)):
        p = twin.StrictProgram(src, "step_site", "site"); tw = twin.Twin(p, sc, 72)
        while not tw.done(): tw.step()
        r[n] = tw.result(sc)
    g = r["v3"]["min_health"] >= r["v2"]["min_health"] - 0.005 and r["v3"]["max_ops_tick"] <= 2400
    ok &= g; print("PASS" if g else "FAIL", sc, r["v2"]["min_health"], "->", r["v3"]["min_health"], "ops", r["v3"]["max_ops_tick"])
# toy of the live bus: alternate ticks, hot-tick temp rises with last duty (live: duty~1 -> ~358-400 K)
for name, src in (("v2", V2), ("v3", V3)):
    p = twin.StrictProgram(src, "step_site", "site"); duty = 1.0; peaks = []; duties = []
    for k in range(60):
        t = 268.0 + 125.0 * duty if k % 2 else 268.0
        c = p.run({"bus_temp_k": t, "battery_pct": 0.9, "solar_flux": 1.0, "loop_a_kpa": 0.0, "loop_b_kpa": 205.0, "health": 0.7})
        duty = c["duty_cycle"]; duties.append(duty)
        if k % 2: peaks.append(t)
    late = peaks[-10:]; avg = sum(duties[-20:]) / 20
    print(name, "peak last10 max %.1f" % max(late), "avg duty last20 %.2f" % avg, "coolant", c["coolant_loop"])
    if name == "v3":
        g = max(late) < 345.0 and avg > 0.3
        ok &= g; print("PASS" if g else "FAIL", "toy bus: peak held under 345 K with useful duty")
print("ALL PASS" if ok else "SOME FAIL")

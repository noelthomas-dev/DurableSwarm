import sys, json
sys.path.insert(0, "onboard"); sys.path.insert(0, "/root/swarm-hackathon/.local/manual/ts-realvm")
import twin
V1 = open("/root/swarm-hackathon/team-sample/site_sw/site_fdir_v1.py").read()
V2 = open("/root/swarm-hackathon/.local/manual/site_fdir_v2.py").read()
ok = True
# 1. regression: every twin scenario, v2 must do at least as well as v1
for sc in twin.STAND_SCENARIOS + ["comms_loss", "flare_blackout"]:
    r = {}
    for name, src in (("v1", V1), ("v2", V2)):
        p = twin.StrictProgram(src, "step_site", "site"); tw = twin.Twin(p, sc, 72)
        while not tw.done(): tw.step()
        r[name] = tw.result(sc)
    good = r["v2"]["min_health"] >= r["v1"]["min_health"] - 1e-9 and r["v2"]["max_ops_tick"] <= 2400
    ok &= good
    print("PASS" if good else "FAIL", sc, "v1", r["v1"]["outcome"], r["v1"]["min_health"], "v2", r["v2"]["outcome"], r["v2"]["min_health"], "ops", r["v2"]["max_ops_tick"])
# 2. leak isolation, real-VM semantics
def trace(seq):
    p = twin.StrictProgram(V2, "step_site", "site"); out = []
    for t in seq:
        base = {"bus_temp_k": 300.0, "battery_pct": 0.9, "solar_flux": 1.0, "health": 0.95}
        base.update(t); out.append(p.call(base)["coolant_loop"] if hasattr(p, "call") else p.run(base)["coolant_loop"])
    return out
cases = {
 "leak_A_decay": ([{"loop_a_kpa": 210 - 17*i, "loop_b_kpa": 210.0} for i in range(6)], lambda o: o[0]=="dual" and all(x=="loop_b" for x in o[1:])),
 "leak_A_anomaly_first_tick": ([{"loop_a_kpa": 161.7, "loop_b_kpa": 205.0, "anomaly_code": "coolant_loop"}], lambda o: o==["loop_b"]),
 "leak_B_decay": ([{"loop_a_kpa": 210.0, "loop_b_kpa": 210 - 10*i} for i in range(4)], lambda o: all(x=="loop_a" for x in o[1:])),
 "latched_after_recovery": ([{"loop_a_kpa": 210.0, "loop_b_kpa": 210.0}, {"loop_a_kpa": 190.0, "loop_b_kpa": 210.0}, {"loop_a_kpa": 189.0, "loop_b_kpa": 205.0}, {"loop_a_kpa": 189.0, "loop_b_kpa": 205.0}], lambda o: o[1:]==["loop_b"]*3),
 "no_leak_hot_dual": ([{"loop_a_kpa": 210.0, "loop_b_kpa": 209.0, "bus_temp_k": 340.0}]*4, lambda o: all(x=="dual" for x in o)),
 "no_loop_telem": ([{}]*3, lambda o: all(x=="dual" for x in o)),
 "cold_stowed_wins": ([{"loop_a_kpa": 150.0, "loop_b_kpa": 210.0, "bus_temp_k": 240.0}], lambda o: o==["stowed"]),
}
for n, (seq, chk) in cases.items():
    try:
        o = trace(seq); good = chk(o)
    except Exception as e:
        o = repr(e); good = False
    ok &= good; print("PASS" if good else "FAIL", n, o)
print("ALL PASS" if ok else "SOME FAIL")

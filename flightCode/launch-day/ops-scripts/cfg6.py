import re, shutil, sys, time
p = "/root/swarm-hackathon/team-sample/config/match.toml"
t = open(p).read()
OLD = '[{kind = "compute_cluster", count = 2}, {kind = "solar_array", count = 3}, {kind = "radiator", count = 2}]'
NEW = '[{kind = "compute_cluster", count = 2}, {kind = "solar_array", count = 3}, {kind = "radiator", count = 3}]'
if t.count(OLD) != 2:
    print("two-cluster module lines not found twice: STOP"); sys.exit(4)
shutil.copy2(p, "/root/swarm-hackathon/.local/pre-fix4-000459/match.toml.two-radiator-" + time.strftime("%H%M%S"))
new = t.replace(OLD, NEW)
for pat, rep in [(r"payload_t = 12\.35", "payload_t = 13.35"), (r"max_missions = 14", "max_missions = 16")]:
    new, n = re.subn(pat, rep, new, count=1)
    if n != 1:
        print("edit did not apply:", pat); sys.exit(6)
new = new.replace("# FIFTH LAUNCH (user 00:27 UTC", "# SIXTH LAUNCH: same two-cluster bus with a third radiator (13.35 t). On relaunch-14 the bus is heat-limited to 0.42 duty\n# at 301 K; with more rejection the v6 program trims up to the 0.60 that the arrays can power.\n# FIFTH LAUNCH (user 00:27 UTC", 1)
open(p, "w").write(new)
print("match.toml updated")

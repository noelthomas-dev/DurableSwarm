import re, shutil, sys, time
p = "/root/swarm-hackathon/team-sample/config/match.toml"
t = open(p).read()
OLD = '[{kind = "compute_cluster", count = 1}, {kind = "solar_array", count = 3}, {kind = "radiator", count = 2}, {kind = "fabricator", count = 1}]'
NEW = '[{kind = "compute_cluster", count = 2}, {kind = "solar_array", count = 3}, {kind = "radiator", count = 2}]'
if t.count(OLD) != 2:
    print("repair-bus module lines not found twice: STOP"); sys.exit(4)
if 'destination_node = "leo_freeflyer"' not in t or "cash_reserve_usd = 5000" not in t:
    print("destination or reserve is not what I expect: STOP"); sys.exit(5)
shutil.copy2(p, "/root/swarm-hackathon/.local/pre-fix4-000459/match.toml.repair-bus-" + time.strftime("%H%M%S"))
new = t.replace(OLD, NEW)
for pat, rep in [(r"payload_t = 13\.45", "payload_t = 12.35"), (r'name = "repair-bus"', 'name = "compute-bus"')]:
    new, n = re.subn(pat, rep, new, count=1)
    if n != 1:
        print("edit did not apply:", pat); sys.exit(6)
new = new.replace("# THIRD LAUNCH (user go 23:24 UTC)", "# FIFTH LAUNCH (user 00:27 UTC: keep trying launches, revenue over debt): two-cluster compute bus, the kit flown on relaunch-10 and -11,\n# into leo_freeflyer beside the repair bus (its fabricator, parts and avionics are in that orbit).\n# THIRD LAUNCH (user go 23:24 UTC)", 1)
open(p, "w").write(new)
print("match.toml updated")

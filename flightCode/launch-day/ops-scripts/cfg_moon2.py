import re, shutil, sys, time
p = "/root/swarm-hackathon/team-sample/config/match.toml"
t = open(p).read()
shutil.copy2(p, "/root/swarm-hackathon/.local/pre-fix4-000459/match.toml.lunar-" + time.strftime("%H%M%S"))
new, n = re.subn(r"(?m)^idle_repay = true.*$", "idle_repay = false                     # saving every dollar of income for the lunar flight\nendgame_repay = false                  # same: do not sweep the flight's cash into debt in the last ticks\nstop_before_end_ticks = 30", t, count=1)
if n != 1:
    print("idle_repay line not found: STOP"); sys.exit(4)
open(p, "w").write(new)
print("match.toml: idle and endgame repay off")

import hashlib, re, sys
p = "/root/swarm-hackathon/team-sample/config/match.toml"
t = open(p).read()
if hashlib.sha256(t.encode()).hexdigest()[:12] != "a8c8d2ed36e0":
    print("match.toml is not the file I installed at 22:52: STOP"); sys.exit(3)
OLD = '[{kind = "compute_cluster", count = 2}, {kind = "solar_array", count = 3}, {kind = "radiator", count = 2}]'
NEW = '[{kind = "compute_cluster", count = 1}, {kind = "solar_array", count = 3}, {kind = "radiator", count = 2}, {kind = "fabricator", count = 1}]'
if t.count(OLD) != 2:
    print("payload module lines not found twice: STOP"); sys.exit(4)
new = t.replace(OLD, NEW)
edits = [(r"payload_t = 12\.3", "payload_t = 13.45"),
         (r'mode = "afford"', 'mode = "interval"                      # the afford-mode payback rule reads dead buses; a person confirms each launch'),
         (r"min_cash_usd = 2500000\.0", "min_cash_usd = 0.0"),
         (r'name = "compute-bus"', 'name = "repair-bus"')]
for pat, rep in edits:
    new, n = re.subn(pat, rep, new, count=1)
    if n != 1:
        print("edit did not apply:", pat); sys.exit(5)
new = new.replace("# HANDS-OFF MODE since", "# THIRD LAUNCH (user go 23:24 UTC): self-repairing bus = 1 compute_cluster + 3 solar_array + 2 radiator + 1 fabricator, 13.45 t.\n# The fabricator is the co-located robotic capability the server asks for before it allows repair in orbit (untested).\n# HANDS-OFF MODE since", 1)
open(p, "w").write(new)
print("match.toml updated:", hashlib.sha256(new.encode()).hexdigest()[:12])

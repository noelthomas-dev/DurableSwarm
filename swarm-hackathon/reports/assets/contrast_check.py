#!/usr/bin/env python3
"""WCAG 2.x contrast check for reports/assets/palette.css.
Usage: python3 reports/assets/contrast_check.py   (exit 1 if any pair fails)
Checks every text token on every surface, every plane colour as text on the
surfaces and on its own -bg fill, body text on each -bg (diagram nodes), body
text on the 16% tinted bands used in sequence diagrams, and non-text 3:1 for
plane borders."""
import re, sys, pathlib
css = (pathlib.Path(__file__).parent / "palette.css").read_text()
V = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", css))
def lum(h):
    c = [int(h[i:i+2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
def ratio(a, b):
    hi, lo = sorted([lum(a), lum(b)], reverse=True); return (hi + 0.05) / (lo + 0.05)
def blend(fg, bg, a):
    return "#" + "".join(f"{round(a*int(fg[i:i+2],16)+(1-a)*int(bg[i:i+2],16)):02x}" for i in (1, 3, 5))
rows = []
def chk(label, fg, bg, need):
    r = ratio(fg, bg); rows.append((r >= need, r, need, label, fg, bg))
surfaces = ["bg", "bg-elev", "bg-elev-2", "bg-code"]
for s in surfaces:
    for t in ["text", "text-dim", "text-faint", "code-text", "link", "warn"]:
        if t in V: chk(f"{t} on {s}", V[t], V[s], 4.5)
planes = ["discovery", "stream", "actions", "markets", "teststand", "mcp", "agent", "coordinator", "human"]
for p in planes:
    c, cbg = V["c-" + p], V[f"c-{p}-bg"]
    for s in ["bg", "bg-elev", "bg-elev-2"]: chk(f"{p} text on {s}", c, V[s], 4.5)
    chk(f"{p} text on {p}-bg", c, cbg, 4.5)
    chk(f"text on {p}-bg (diagram node)", V["text"], cbg, 4.5)
    chk(f"text on {p} 16% band", V["text"], blend(c, V["bg-elev"], .16), 4.5)
    chk(f"{p} tag on 12% tint", c, blend(c, V["bg-elev"], .12), 4.5)
    chk(f"{p} border vs bg-elev (non-text)", c, V["bg-elev"], 3.0)
bad = [r for r in rows if not r[0]]
for ok, r, need, label, fg, bg in rows:
    if not ok or "-v" in sys.argv: print(f"{'OK  ' if ok else 'FAIL'} {r:5.2f} (need {need})  {label}  {fg} on {bg}")
print(f"{len(rows) - len(bad)}/{len(rows)} pairs pass; minimum ratio {min(r[1] for r in rows):.2f}")
sys.exit(1 if bad else 0)

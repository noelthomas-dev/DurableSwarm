"""Build reports/strategy.html from strategy.template.html + out/*.txt.

Usage (from reports/analysis):  python3 econ_launch.py > out/econ_launch.txt  (etc., see run_all.sh)
                                python3 build_strategy.py
Placeholders in the template:
  {{OUT:<file>}}   -> HTML-escaped contents of out/<file>
  {{SVG_DEMAND}}   -> demand-curve chart (computed here from the doc formula)
  {{SVG_NEV}}      -> illustrative NEV trajectories (from out/nev_trajectories.json)
"""
import html, json, math, pathlib, re

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out"
TEMPLATE = HERE / "strategy.template.html"
TARGET = HERE.parent / "strategy.html"


def svg_demand() -> str:
    W, H, L, B, T, R = 640, 280, 56, 40, 14, 16
    xmax = 6.0
    def X(x): return L + (W - L - R) * x / xmax
    def Y(y): return T + (H - T - B) * (1 - y)
    pts = " ".join(f"{X(i/50):.1f},{Y(1/(1+0.65*i/50)):.1f}" for i in range(0, int(xmax*50)+1))
    rev = " ".join(f"{X(i/50):.1f},{Y((i/50)/(1+0.65*i/50)/(1/0.65)):.1f}" for i in range(0, int(xmax*50)+1))
    grid = []
    for gx in range(0, 7):
        grid.append(f'<line x1="{X(gx):.1f}" y1="{Y(0):.1f}" x2="{X(gx):.1f}" y2="{Y(1):.1f}" class="grid"/>'
                    f'<text x="{X(gx):.1f}" y="{Y(0)+16:.1f}" class="axis" text-anchor="middle">{gx}</text>')
    for gy in (0, 0.25, 0.5, 0.75, 1.0):
        grid.append(f'<line x1="{X(0):.1f}" y1="{Y(gy):.1f}" x2="{X(xmax):.1f}" y2="{Y(gy):.1f}" class="grid"/>'
                    f'<text x="{X(0)-6:.1f}" y="{Y(gy)+4:.1f}" class="axis" text-anchor="end">{gy:.2f}</text>')
    marks = []
    for x, label in ((1.0, "Q = Q_cap: price 0.61"), (1.54, "price halves at 1.54 Q_cap")):
        y = 1 / (1 + 0.65 * x)
        marks.append(f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="4" class="mark"/>'
                     f'<text x="{X(x)+8:.1f}" y="{Y(y)-8:.1f}" class="lbl">{label}</text>')
    return f'''<svg viewBox="0 0 {W} {H}" role="img" aria-label="Price and world revenue versus world supply" class="chart">
<title>Macro demand curve: price falls, world revenue saturates</title>
{''.join(grid)}
<polyline points="{pts}" class="line-price"/>
<polyline points="{rev}" class="line-rev"/>
{''.join(marks)}
<text x="{X(3.2):.1f}" y="{Y(0.36):.1f}" class="lbl price">price / P_base</text>
<text x="{X(3.6):.1f}" y="{Y(0.79):.1f}" class="lbl rev">world revenue / R_max</text>
<text x="{(L+W-R)/2:.1f}" y="{H-4}" class="axis" text-anchor="middle">world supply Q_world / Q_cap</text>
</svg>'''


SERIES_COLORS = ["#4ade80", "#fb923c", "#b392f0", "#f472b6", "#2dd4bf", "#58a6ff", "#9ca3af", "#facc15"]


def svg_nev() -> str:
    data = json.loads((OUT / "nev_trajectories.json").read_text())
    W, H, L, B, T, R = 680, 330, 56, 40, 14, 190
    tmax = 270
    ymin, ymax = 0.0, math.ceil(max(max(v) for v in data.values()) / 10) * 10
    def X(t): return L + (W - L - R) * t / tmax
    def Y(y): return T + (H - T - B) * (1 - (y - ymin) / (ymax - ymin))
    parts = []
    for gx in range(0, tmax + 1, 30):
        parts.append(f'<line x1="{X(gx):.1f}" y1="{Y(ymin):.1f}" x2="{X(gx):.1f}" y2="{Y(ymax):.1f}" class="grid"/>'
                     f'<text x="{X(gx):.1f}" y="{Y(ymin)+16:.1f}" class="axis" text-anchor="middle">{gx}</text>')
    for gy in range(0, int(ymax) + 1, 10):
        parts.append(f'<line x1="{X(0):.1f}" y1="{Y(gy):.1f}" x2="{X(tmax):.1f}" y2="{Y(gy):.1f}" class="grid"/>'
                     f'<text x="{X(0)-6:.1f}" y="{Y(gy)+4:.1f}" class="axis" text-anchor="end">${gy}M</text>')
    for i, (name, v) in enumerate(data.items()):
        c = SERIES_COLORS[i % len(SERIES_COLORS)]
        pts = " ".join(f"{X(t):.1f},{Y(y):.1f}" for t, y in enumerate(v) if t % 3 == 0 or t == tmax)
        w = 3.2 if name.startswith("Hybrid") else 1.8
        dash = ' stroke-dasharray="5 3"' if name.startswith("H ") else ""
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="{w}"{dash}><title>{html.escape(name)}: ${v[-1]:.1f}M at t=270</title></polyline>')
        ly = T + 14 + i * 20
        parts.append(f'<line x1="{W-R+10}" y1="{ly-4}" x2="{W-R+28}" y2="{ly-4}" stroke="{c}" stroke-width="{w}"{dash}/>'
                     f'<text x="{W-R+32}" y="{ly}" class="lbl">{html.escape(name[:34])}</text>')
    parts.append(f'<text x="{(L+W-R)/2:.1f}" y="{H-4}" class="axis" text-anchor="middle">real minutes after 10:30 (60 ticks per minute)</text>')
    return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Illustrative NEV paths by strategy archetype" class="chart">'
            f'<title>Illustrative expected NEV by archetype (assumed parameters)</title>{"".join(parts)}</svg>')


def main() -> None:
    tpl = TEMPLATE.read_text()
    def out_sub(m):
        return html.escape((OUT / m.group(1)).read_text().rstrip())
    page = re.sub(r"\{\{OUT:([\w.\-]+)\}\}", out_sub, tpl)
    page = page.replace("{{SVG_DEMAND}}", svg_demand()).replace("{{SVG_NEV}}", svg_nev())
    left = re.findall(r"\{\{[^}]+\}\}", page)
    if left:
        raise SystemExit(f"unfilled placeholders: {left}")
    TARGET.write_text(page)
    print(f"wrote {TARGET} ({len(page):,} bytes)")


if __name__ == "__main__":
    main()

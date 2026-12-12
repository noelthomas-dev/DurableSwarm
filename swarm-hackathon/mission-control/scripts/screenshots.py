"""Headless screenshots of every dashboard view (desktop 1600x1000) -> docs/screenshots/<view>.png.

  uv run python scripts/screenshots.py [--url http://localhost:8201] [--out docs/screenshots] [--width 1600]
Also fails (exit 1) on any page error or console error, so it doubles as a UI smoke test.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

VIEWS = ["overview", "fleet", "flights", "markets", "contracts", "rivals", "comms", "log", "surveys", "catalog", "health"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8201")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "docs/screenshots"))
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=1000)
    ap.add_argument("--views", default=",".join(VIEWS))
    ap.add_argument("--full", action="store_true", help="full-page screenshots instead of the first screen")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": args.width, "height": args.height})
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        for v in args.views.split(","):
            pg.goto(f"{args.url}/#/{v}")
            pg.wait_for_timeout(2500)  # first fetch + one live refresh
            if v == "markets":
                rows = pg.locator(".t.clickable tbody tr")
                if rows.count():
                    rows.first.click()
                    pg.wait_for_timeout(1200)
            f = out / f"{v}.png"
            pg.screenshot(path=str(f), full_page=args.full)
            h = pg.evaluate("document.documentElement.scrollHeight")
            sw = pg.evaluate("document.documentElement.scrollWidth")
            print(f"{v:10} -> {f.name}  page height {h}px  scrollWidth {sw}px{'  (H-SCROLL!)' if sw > args.width else ''}")
        b.close()
    for e in errors:
        print(e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

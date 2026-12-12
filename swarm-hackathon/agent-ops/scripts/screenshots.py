"""Playwright screenshots of the dashboard: board + each bottom tab, at desktop width.
Exits 1 on any page error or console error. Usage: python scripts/screenshots.py [url] [outdir] [prefix]"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8301"
out = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots")
prefix = sys.argv[3] if len(sys.argv) > 3 else ""
out.mkdir(parents=True, exist_ok=True)
errors = []
with sync_playwright() as p:
    b = p.chromium.launch()
    for width, tag in ((1600, ""), (390, "-mobile")):
        page = b.new_page(viewport={"width": width, "height": 1000})
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type == "error" else None)
        page.add_init_script("localStorage.setItem('agentops.actor', 'screenshot-bot')")
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(out / f"{prefix}overview{tag}.png"), full_page=False)
        if tag:
            page.screenshot(path=str(out / f"{prefix}overview{tag}-full.png"), full_page=True)
            sw = page.evaluate("document.documentElement.scrollWidth")
            if sw > width + 1:
                errors.append(f"horizontal scroll at {width}px: scrollWidth={sw}")
            page.close()
            continue
        page.screenshot(path=str(out / f"{prefix}full.png"), full_page=True)
        for label, name in (("Plans & execution", "plans"), ("Agent threads", "threads"), ("Approvals history", "approvals"),
                            ("Budget", "budget"), ("Standing orders", "orders"), ("Activity", "activity")):
            page.get_by_role("tab", name=label).click()
            page.wait_for_timeout(1200)
            page.locator("section.bottom").screenshot(path=str(out / f"{prefix}tab-{name}.png"))
        sw = page.evaluate("document.documentElement.scrollWidth")
        if sw > width + 1:
            errors.append(f"horizontal scroll at {width}px: scrollWidth={sw}")
        page.close()
    b.close()
print("\n".join(errors) if errors else "no page/console errors")
sys.exit(1 if errors else 0)

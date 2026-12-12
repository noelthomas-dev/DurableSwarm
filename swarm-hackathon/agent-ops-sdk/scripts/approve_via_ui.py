"""Demo helper: approve one card through the dashboard UI (clicks the real button). Usage: approve_via_ui.py CARD_ID [name]"""
import sys

from playwright.sync_api import sync_playwright

card_id, who = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "demo-human")
with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1600, "height": 1100})
    page.add_init_script(f"localStorage.setItem('agentops.actor', {who!r})")
    page.goto("http://localhost:8301", wait_until="networkidle")
    card = page.locator("article.ocard", has=page.locator(f"text={card_id}"))
    if card.count() == 0:   # card_id is shown in the evidence line ("from run-...") only; match on the title instead
        card = page.locator("article.ocard").filter(has_text=sys.argv[3] if len(sys.argv) > 3 else card_id)
    card.first.scroll_into_view_if_needed()
    card.first.screenshot(path="docs/screenshots/e2e-1-card-before-approve.png")
    card.first.get_by_role("button", name="Approve & execute").click()
    page.wait_for_timeout(2500)
    card.first.screenshot(path="docs/screenshots/e2e-2-card-after-approve.png")
    print(card.first.locator(".msg").inner_text() if card.first.locator(".msg").count() else "no message")
    b.close()

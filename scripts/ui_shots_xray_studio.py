"""Screenshots for Fit X-ray and Outreach Studio (1280x800, dark).
Usage: .venv/bin/python scripts/ui_shots_xray_studio.py
Generates (or reuses) an Addepar hiring-manager draft; the draft is only displayed, never sent."""
import time
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:3010"
OUT = "/workspace/job-assistant/ui-screenshots"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
    pg.add_init_script("localStorage.setItem('jobassist.theme', 'dark'); document.documentElement.classList.add('dark');")
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("[data-testid='job-card']")
    pg.locator("[data-testid='job-card']", has_text="Addepar").first.click()
    time.sleep(0.8)
    pg.click("[data-testid='tab-xray']")
    pg.wait_for_selector("[data-testid='xray-total']")
    time.sleep(0.5)
    pg.evaluate("document.querySelector('[data-testid=tab-panel-xray]').scrollIntoView({block:'start'})")
    time.sleep(0.3)
    pg.screenshot(path=f"{OUT}/ui_fit_xray.png")
    pg.click("[data-testid='tab-outreach']")
    pg.wait_for_selector("[data-testid='outreach-studio']")
    time.sleep(0.5)
    if not pg.locator("[data-testid='studio-body']").count():
        pg.click("[data-testid='studio-generate']")
        pg.wait_for_selector("[data-testid='studio-body']", timeout=60000)
    pg.wait_for_selector("[data-testid='claims-audit']")
    time.sleep(0.6)
    pg.evaluate("document.querySelector('[data-testid=outreach-studio]').scrollIntoView({block:'start'})")
    time.sleep(0.3)
    pg.screenshot(path=f"{OUT}/ui_outreach_studio.png")
    # extra: live re-audit on edit (typed into the textarea only; nothing saved or sent)
    ta = pg.locator("[data-testid='studio-body']")
    ta.click()
    ta.press("Control+End")
    ta.type(" I did Addepar integrations with GPT-4o hybrid search, a guaranteed 40% gain, and Bedrock in production at $300k.")
    time.sleep(1.2)
    pg.evaluate("document.querySelector('[data-testid=claims-audit]').scrollIntoView({block:'end'})")
    time.sleep(0.3)
    pg.screenshot(path=f"{OUT}/ui_outreach_audit_flags.png")
    b.close()
print("saved")

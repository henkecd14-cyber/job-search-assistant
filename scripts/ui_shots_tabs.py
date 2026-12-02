"""1280px screenshots of the Jobs list and each details tab (local only, signed-in via a fresh session token).
Usage: PYTHONPATH=. .venv/bin/python scripts/ui_shots_tabs.py ["Company name to select"]"""
import sys
import time
from playwright.sync_api import sync_playwright
from jobassist import auth

URL = "http://127.0.0.1:3010"
OUT = "/workspace/job-assistant/ui-screenshots"
PICK = sys.argv[1] if len(sys.argv) > 1 else "Addepar"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
    ctx.add_cookies([{"name": auth.COOKIE, "value": auth.issue_token(), "url": URL}])
    pg = ctx.new_page()
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("[data-testid=job-row]")
    loc = pg.locator("[data-testid=job-row]", has_text=PICK)
    (loc.first if loc.count() else pg.locator("[data-testid=job-row]").first).click()
    time.sleep(1.5)
    pg.locator("[data-testid=tab-fit]").click(); time.sleep(1.2)
    pg.screenshot(path=f"{OUT}/jobs_list_1280.png"); print("jobs_list_1280.png")
    for t in ("fit", "company", "prep", "outreach"):
        pg.locator(f"[data-testid=tab-{t}]").click()
        time.sleep(1.8)
        insp = pg.locator("[data-testid=inspector]")
        insp.screenshot(path=f"{OUT}/tab_{t}_1280.png"); print(f"tab_{t}_1280.png")
    ctx.close(); b.close()

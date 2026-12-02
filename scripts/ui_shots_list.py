"""List-view default screenshots (dark, real app, Addepar selected).
Usage: .venv/bin/python scripts/ui_shots_list.py"""
import time
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:3010"
OUT = "/workspace/job-assistant/ui-screenshots"

def shot(b, w, h, name):
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1)
    pg = ctx.new_page()
    pg.add_init_script("localStorage.setItem('jobassist.theme','dark'); localStorage.setItem('jobassist.view','table'); localStorage.setItem('jobassist.viewListDefault.v1','1');")
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("[data-testid=job-row]")
    loc = pg.locator("[data-testid=job-row]", has_text="Addepar")
    if loc.count():
        loc.first.click()
    time.sleep(1.0)
    pg.screenshot(path=f"{OUT}/{name}")
    ctx.close()
    print(name)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    shot(b, 1920, 1080, "ui_list_default_1920.png")
    shot(b, 1280, 800, "ui_list_default_1280.png")
    b.close()
print("done")

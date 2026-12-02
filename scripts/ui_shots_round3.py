"""Round 3 screenshots (dark, real app, Addepar selected, Timeline tab).
Usage: .venv/bin/python scripts/ui_shots_round3.py"""
import time
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:3010"
OUT = "/workspace/job-assistant/ui-screenshots"

def shot(b, w, h, name, scroll_inspector=True):
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, has_touch=(w < 900), is_mobile=(w < 500))
    pg = ctx.new_page()
    pg.add_init_script("localStorage.setItem('jobassist.theme','dark');")
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("[data-testid='job-card']")
    pg.locator("[data-testid='job-card']", has_text="Addepar").first.click()
    time.sleep(1.0)
    pg.click("[data-testid='tab-timeline']")
    pg.wait_for_selector("[data-testid='tl-event']")
    time.sleep(1.0)
    if scroll_inspector:
        if w >= 1024:
            pg.evaluate("""() => { const i = document.querySelector('[data-testid=inspector]'); const t = document.querySelector('[data-testid=tl-evidence]');
              i.scrollTop = t.getBoundingClientRect().top - i.getBoundingClientRect().top + i.scrollTop - 56; }""")
        else:
            off = 260 if w >= 700 else 0
            pg.evaluate("(off) => { const i = document.querySelector('[data-testid=inspector]'); window.scrollTo(0, i.getBoundingClientRect().top + window.scrollY - off); }", off)
        time.sleep(0.4)
    pg.screenshot(path=f"{OUT}/{name}")
    ctx.close()

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    shot(b, 1920, 1080, "ui_timeline_1920.png")
    shot(b, 1280, 800, "ui_timeline_1280.png")
    shot(b, 390, 844, "ui_mobile_390.png")
    shot(b, 820, 1180, "ui_tablet_820.png")
    b.close()
print("done")

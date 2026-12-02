"""Capture the local UI.
Usage: .venv/bin/python scripts/ui_screenshot.py [out.png] [job title substring]
       [--settings] [--glossary] [--tip fit] [--card skill:AWS] [--tab role]
       [--gap AWS] [--how] [--full] [--viewport 1280x800]
"""
import sys, time
from playwright.sync_api import sync_playwright

args = sys.argv[1:]
out = "ui-screenshots/ui.png"
pick = None
flags = {"settings": False, "full": False, "glossary": False, "how": False, "search": False}
tip = None
card = None
tab = None
gap = None
view = None
sidebar = None
theme = None
viewport = (1512, 1400)
rest = []
i = 0
while i < len(args):
    a = args[i]
    if a in ("--settings", "--full", "--glossary", "--how"):
        flags[a[2:]] = True
        i += 1
        continue
    if a == "--tip":
        tip = args[i + 1]; i += 2; continue
    if a == "--card":
        card = args[i + 1]; i += 2; continue
    if a == "--tab":
        tab = args[i + 1]; i += 2; continue
    if a == "--gap":
        gap = args[i + 1]; i += 2; continue
    if a == "--viewport":
        w, h = args[i + 1].lower().split("x")
        viewport = (int(w), int(h)); i += 2; continue
    if a == "--view":
        view = args[i + 1]; i += 2; continue
    if a == "--sidebar":
        sidebar = args[i + 1]; i += 2; continue
    if a == "--search":
        flags["search"] = True; i += 1; continue
    if a == "--theme":
        theme = args[i + 1]; i += 2; continue
    rest.append(a); i += 1
if rest:
    out = rest[0]
if len(rest) > 1:
    pick = rest[1]

qs = []
if flags["settings"]: qs.append("settings=1")
if flags["glossary"]: qs.append("glossary=1")
if flags["how"]: qs.append("how=1")
if tip: qs.append(f"tip={tip}")
if card: qs.append(f"card={card}")
if tab: qs.append(f"tab={tab}")
if gap: qs.append(f"gap={gap}")
if view: qs.append(f"view={view}")
if sidebar is not None: qs.append(f"sidebar={sidebar}")
if flags.get("search"): qs.append("search=1")
if theme: qs.append(f"theme={theme}")
if tab and not flags["full"] and not gap:
    qs.append("matrix=0")
url = "http://127.0.0.1:3010" + (("?" + "&".join(qs)) if qs else "")

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": viewport[0], "height": viewport[1]}, device_scale_factor=1)
    if theme in ("dark", "light"):
        pg.add_init_script(f"localStorage.setItem('jobassist.theme', '{theme}');")
        if theme == "dark":
            pg.add_init_script("document.documentElement.classList.add('dark');")
        else:
            pg.add_init_script("document.documentElement.classList.remove('dark');")
    pg.goto(url, wait_until="networkidle")
    pg.wait_for_selector("[data-testid='job-card'], [data-testid='job-row'], [data-testid='empty-state'], [data-testid='error-state'], [data-testid='command-palette']", timeout=20000)
    pg.wait_for_selector("[data-testid='kpi-strip']")
    if pick:
        loc = pg.locator("[data-testid='job-card'], [data-testid='job-row']", has_text=pick)
        if loc.count():
            loc.first.click()
            time.sleep(0.8)
    if flags["settings"]:
        pg.wait_for_selector("[data-testid='settings-panel']")
        # AI usage panel is fetched after open; wait if present in this build
        try:
            pg.wait_for_selector("[data-testid='ai-usage']", timeout=8000)
            # wait out the loading state
            pg.wait_for_function(
                "() => { const el = document.querySelector('[data-testid=\'ai-usage\']'); return el && !el.textContent.includes('Loading usage'); }",
                timeout=8000,
            )
            pg.evaluate("""
              const el = document.querySelector('[data-testid="ai-usage"]');
              const back = document.querySelector('[data-testid="settings-backdrop"]');
              if (el) {
                el.scrollIntoView({block: 'start', inline: 'nearest'});
                const r = el.getBoundingClientRect();
                if (back && r.bottom > window.innerHeight - 8) {
                  back.scrollBy(0, r.bottom - (window.innerHeight - 16));
                }
              }
            """)
        except Exception:
            pass
    if flags["glossary"]:
        pg.wait_for_selector("[data-testid='glossary-body']")
    if flags["how"]:
        pg.wait_for_selector("[data-testid='how-it-works']")
    if tab:
        pg.wait_for_selector(f"[data-testid='tab-panel-{tab}'], [data-testid='tab-{tab}']")
        # click the tab in case the query didn't apply before hydration
        tab_btn = pg.locator(f"[data-testid='tab-{tab}']")
        if tab_btn.count():
            tab_btn.first.click()
            time.sleep(0.4)
        pg.wait_for_selector(f"[data-testid='tab-panel-{tab}']")
        insp = pg.locator("[data-testid='inspector']")
        if insp.count():
            insp.first.scroll_into_view_if_needed()
            time.sleep(0.3)
    if gap:
        pg.wait_for_selector("[data-testid='active-gap'], [data-testid='gap-strip']")
    if card:
        pg.wait_for_selector("[data-testid$='-card'], [data-testid='hover-card']", timeout=8000)
    if tip:
        pg.wait_for_selector(f"[data-testid='col-{tip}'].show, [data-testid='col-{tip}']")
        loc = pg.locator(f"[data-testid='col-{tip}']")
        if loc.count():
            loc.first.scroll_into_view_if_needed()
    time.sleep(0.6)
    pg.screenshot(path=out, full_page=flags["full"])
    b.close()
print("saved", out)

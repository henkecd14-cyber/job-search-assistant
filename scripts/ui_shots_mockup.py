"""Polished mockup screenshots from the live dashboard. Real data only.
Usage: .venv/bin/python scripts/ui_shots_mockup.py
"""
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT = Path("/workspace/job-assistant/ui-screenshots")
URL = "http://127.0.0.1:3010"

SHOTS = [
    ("hero", 1920, 1080, "overview"),
    ("hero", 1280, 800, "overview"),
    ("xray", 1920, 1080, "xray"),
    ("xray", 1280, 800, "xray"),
    ("outreach", 1920, 1080, "outreach"),
    ("outreach", 1280, 800, "outreach"),
    ("matrix", 1920, 1080, "matrix"),
    ("matrix", 1280, 800, "matrix"),
]


def wait_ring_done(pg, timeout=8000):
    """Wait until the inspector ring has reached the real one-decimal score."""
    try:
        pg.wait_for_function(
            """() => {
              const el = document.querySelector('[data-testid="inspector-fit"]');
              if (!el) return false;
              const target = el.getAttribute('data-score');
              const num = el.querySelector('.fit-ring-num');
              return num && target && num.textContent.trim() === target;
            }""",
            timeout=timeout,
        )
    except Exception:
        time.sleep(1.0)


def open_addepar(pg):
    pg.wait_for_selector("[data-testid='job-card']")
    loc = pg.locator("[data-testid='job-card']", has_text="Addepar")
    if loc.count():
        loc.first.click()
    pg.wait_for_selector("[data-testid='inspector']")
    wait_ring_done(pg)


def goto(pg, w, h, theme_already=False):
    pg.set_viewport_size({"width": w, "height": h})
    pg.goto(URL + "?theme=dark&matrix=0", wait_until="networkidle")
    pg.wait_for_selector("[data-testid='kpi-strip']")
    time.sleep(0.3)


def shot_matrix(pg, path):
    # Skill Gap Matrix is its own nav view
    btn = pg.locator("[data-testid='nav-gaps'], [data-testid='matrix-toggle']")
    if btn.count():
        btn.first.click()
    else:
        # sidebar label
        pg.locator("text=Skill Gap Matrix").first.click()
    pg.wait_for_selector("[data-testid='gap-matrix'], [data-testid='gap-matrix-view']")
    time.sleep(0.5)
    pg.screenshot(path=str(path))


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(device_scale_factor=1)
        pg.add_init_script(
            "localStorage.setItem('jobassist.theme', 'dark');"
            "document.documentElement.classList.add('dark');"
            "localStorage.setItem('jobassist.matrixOpen', '0');"
        )
        for name, w, h, kind in SHOTS:
            path = OUT / f"mockup_{name}_{w}x{h}.png"
            goto(pg, w, h)
            if kind == "matrix":
                shot_matrix(pg, path)
            else:
                open_addepar(pg)
                if kind == "xray":
                    pg.click("[data-testid='tab-xray']")
                    pg.wait_for_selector("[data-testid='tab-panel-xray'], [data-testid='xray-total']")
                    pg.evaluate("document.querySelector('[data-testid=tab-panel-xray],[data-testid=xray-total]')?.scrollIntoView({block:'start'})")
                    time.sleep(0.4)
                elif kind == "outreach":
                    pg.click("[data-testid='tab-outreach']")
                    pg.wait_for_selector("[data-testid='outreach-studio']")
                    # Wait for the cached draft GET before deciding to generate.
                    time.sleep(0.8)
                    if not pg.locator("[data-testid='studio-body']").count():
                        pg.click("[data-testid='studio-generate']")
                        pg.wait_for_selector("[data-testid='studio-body']", timeout=60000)
                    pg.wait_for_function(
                        """() => {
                          const el = document.querySelector('[data-testid="outreach-studio"]');
                          return el && el.querySelector('[data-testid="studio-body"]')
                            && !el.textContent.includes('Drafting');
                        }""",
                        timeout=60000,
                    )
                    pg.wait_for_selector("[data-testid='claims-audit'], [data-testid='audit-chips']")
                    pg.evaluate("document.querySelector('[data-testid=outreach-studio]')?.scrollIntoView({block:'start'})")
                    time.sleep(0.4)
                else:
                    # hero: overview, ring complete, no extra scroll
                    time.sleep(0.3)
                pg.screenshot(path=str(path))
            print("saved", path)
        b.close()


if __name__ == "__main__":
    main()

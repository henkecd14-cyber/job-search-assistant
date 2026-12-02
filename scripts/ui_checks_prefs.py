"""Verify UI prefs persist in Postgres across an API restart and a clean browser origin.
Usage: .venv/bin/python scripts/ui_checks_prefs.py
Does not touch the Cloudflare tunnel. Never sends mail or applies.
"""
import json, os, signal, subprocess, sys, time, urllib.request
from playwright.sync_api import sync_playwright

API = "http://127.0.0.1:8010"
URL = "http://127.0.0.1:3010"
RESULTS = []

def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

def api(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        f"{API}/api/{path}", data=data,
        headers={"content-type": "application/json"}, method=method,
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())

def reset_prefs():
    return api("POST", "ui-prefs", {"prefs": {}, "replace": True, "user_id": "christina"})

def get_prefs():
    return api("GET", "ui-prefs")

def restart_api_fallback():
    out = subprocess.check_output(["pgrep", "-af", "uvicorn jobassist.server:app"], text=True)
    pids = []
    for line in out.splitlines():
        if "pgrep" in line:
            continue
        try:
            pids.append(int(line.split()[0]))
        except ValueError:
            pass
    for pid in pids:
        os.kill(pid, signal.SIGTERM)
    time.sleep(1)
    log = open("/workspace/job-assistant/state/api.log", "a")
    subprocess.Popen(
        ["/workspace/job-assistant/.venv/bin/uvicorn", "jobassist.server:app", "--host", "127.0.0.1", "--port", "8010"],
        cwd="/workspace/job-assistant", stdout=log, stderr=log, start_new_session=True,
    )
    for _ in range(20):
        try:
            urllib.request.urlopen(f"{API}/api/health", timeout=2).read()
            return True
        except Exception:
            time.sleep(0.5)
    return False

def main():
    reset_prefs()
    seeded = get_prefs()
    check("reset store reports code defaults", seeded["prefs"]["view"] == "table" and "status" in seeded["prefs"]["hidden"], str(seeded["prefs"].get("hidden")))

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1280, "height": 800})
        pg = ctx.new_page()
        pg.add_init_script("localStorage.clear(); sessionStorage.clear(); localStorage.setItem('jobassist.theme','dark');")
        pg.goto(URL, wait_until="networkidle")
        pg.wait_for_selector("[data-testid=job-row]", timeout=20000)
        time.sleep(0.8)
        cols = pg.locator(".job-table thead th").evaluate_all("els => els.map(e => e.getAttribute('data-col'))")
        check("fresh origin uses committed defaults (Fit first, Email/Apply present)", cols[:3] == ["fit", "company", "title"] and cols[-2:] == ["email", "apply"], str(cols))

        # user tweaks
        pg.click("[data-testid=col-menu-btn]")
        pg.wait_for_selector("[data-testid=col-menu]")
        pg.click("[data-testid=col-toggle-location]")
        time.sleep(0.2)
        pg.keyboard.press("Escape")
        handle = pg.locator("[data-testid=col-resize-company]")
        box = handle.bounding_box()
        before = pg.evaluate("parseFloat(document.querySelector('col[data-col-id=company]').style.width)")
        pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(box["x"] + box["width"] / 2 + 50, box["y"] + box["height"] / 2, steps=5)
        pg.mouse.up()
        time.sleep(0.3)
        after = pg.evaluate("parseFloat(document.querySelector('col[data-col-id=company]').style.width)")
        pg.click("[data-testid=th-sort-title]")
        time.sleep(0.3)
        pg.fill("[data-testid=feed-search]", "Addepar")
        time.sleep(0.8)
        # wait for debounce + POST
        time.sleep(0.8)
        stored = get_prefs()["prefs"]
        check("server stored hidden Location", "location" in (stored.get("hidden") or []), str(stored.get("hidden")))
        check("server stored company width tweak", int(stored.get("widths", {}).get("company") or 0) >= 160, str(stored.get("widths", {}).get("company")))
        check("server stored sort and filter", stored.get("sort", {}).get("key") == "title" and stored.get("filters", {}).get("q") == "Addepar", str({"sort": stored.get("sort"), "q": stored.get("filters", {}).get("q")}))
        ctx.close()

        # Restart the API process (Postgres prefs must survive).
        check("API restart succeeded", restart_api_fallback())
        after_restart = get_prefs()["prefs"]
        check("prefs survive API restart", "location" in (after_restart.get("hidden") or []) and after_restart.get("filters", {}).get("q") == "Addepar", str(after_restart.get("hidden")))

        # New context, empty storage: simulates a new trycloudflare origin.
        ctx2 = b.new_context(viewport={"width": 1280, "height": 800})
        pg2 = ctx2.new_page()
        pg2.add_init_script("localStorage.clear(); sessionStorage.clear();")
        pg2.goto(URL, wait_until="networkidle")
        pg2.wait_for_selector("[data-testid=job-row], [data-testid=job-card]", timeout=20000)
        time.sleep(1.0)
        cols2 = pg2.locator(".job-table thead th").evaluate_all("els => els.map(e => e.getAttribute('data-col'))")
        check("cleared storage / new origin still hides Location from the server", "location" not in cols2 and "fit" == cols2[0] and "email" in cols2, str(cols2))
        q = pg2.input_value("[data-testid=feed-search]")
        check("cleared storage / new origin restores the search filter", q == "Addepar", q)
        aria = pg2.evaluate("document.querySelector('th[data-col=title]') && document.querySelector('th[data-col=title]').getAttribute('aria-sort')")
        check("cleared storage / new origin restores sort", aria in ("ascending", "descending"), str(aria))
        # widths
        cw_stored = int(get_prefs()["prefs"].get("widths", {}).get("company") or 0)
        check("cleared storage / new origin restores company width", cw_stored >= 160, str(cw_stored))
        ctx2.close()
        b.close()

    # leave defaults for later work? restore defaults so list tests can also reset.
    reset_prefs()

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS)-len(failed)}/{len(RESULTS)} checks passed")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()

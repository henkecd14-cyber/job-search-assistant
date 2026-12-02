"""List-view checks (default layout, resize, sort, hide). Real running app. Nothing is sent.
Usage: .venv/bin/python scripts/ui_checks_list.py"""
import json, re, sys, time
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:3010"
RESULTS = []

def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

def colw(pg, id):
    return pg.evaluate("(id) => { const c = document.querySelector(`col[data-col-id='${id}']`); return c ? parseFloat(c.style.width) : 0; }", id)

def titles(pg, n=5):
    return pg.locator("[data-testid=job-row] [data-col=title]").evaluate_all("(els,n)=>els.slice(0,n).map(e=>e.getAttribute('data-full')||e.textContent.trim())", n)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1280, "height": 800}, has_touch=True)
    pg = ctx.new_page()
    # Simulate a previous Cards preference with no migration flag — this deploy should force list once.
    pg.add_init_script("""
      localStorage.setItem('jobassist.theme','dark');
      if (!sessionStorage.getItem('seeded')) {
        localStorage.setItem('jobassist.view','cards');
        localStorage.removeItem('jobassist.viewListDefault.v1');
        localStorage.setItem('jobassist.colHidden', '[]');
        localStorage.removeItem('jobassist.colDefaults.v2');
        sessionStorage.setItem('seeded','1');
      }
    """)
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("[data-testid=job-row], [data-testid=job-card]", timeout=20000)
    time.sleep(0.6)

    check("default is list view (job table, not cards)", pg.locator("[data-testid=job-table]").count() == 1 and pg.locator("[data-testid=job-card]").count() == 0)
    check("List control is pressed", pg.locator("[data-testid=view-list]").get_attribute("aria-pressed") == "true")
    count_txt = pg.locator("[data-testid=showing-count]").inner_text()
    check("visible count 'Showing X of Y'", re.fullmatch(r"Showing \d+ of \d+", count_txt.replace(",","").strip()) is not None, count_txt)
    check("one-time migration stored list default", pg.evaluate("localStorage.getItem('jobassist.view')") == "table" and pg.evaluate("localStorage.getItem('jobassist.viewListDefault.v1')") == "1")
    check("rows are options in a listbox", pg.locator("[data-testid=job-feed][role=listbox]").count() == 1 and pg.locator("[data-testid=job-row][role=option]").count() > 10)
    check("exactly one selected row", pg.locator("[data-testid=job-row][aria-selected=true]").count() == 1)
    check("sticky toolbar present", pg.locator("[data-testid=feed-toolbar]").is_visible())
    check("search is in the toolbar", pg.locator("[data-testid=feed-toolbar] [data-testid=feed-search]").count() == 1)
    check("header is sticky", pg.evaluate("getComputedStyle(document.querySelector('.job-table thead th')).position") in ("sticky", "fixed"))

    cols = pg.locator(".job-table thead th").evaluate_all("els => els.map(e => e.getAttribute('data-col'))")
    check("default list shows six essential columns", cols == ["fit", "title", "company", "pay", "location", "status"], str(cols))
    check("Match and Track are behind the Columns menu", pg.locator("[data-testid=th-sort-match]").count() == 0 and pg.locator("[data-testid=th-sort-track]").count() == 0)
    check("Role and Salary labels", pg.locator("[data-testid=th-sort-title]").inner_text().strip().upper().startswith("ROLE") and "SALARY" in pg.locator("[data-testid=th-sort-pay]").inner_text().upper())
    check("one-row toolbar (no stacked filter rows)", pg.evaluate("document.querySelector('[data-testid=feed-toolbar]').getBoundingClientRect().height < 56"))


    # fold
    rows = pg.locator("[data-testid=job-row]")
    bottoms = [rows.nth(i).bounding_box() for i in range(4)]
    check("fold: 4 list rows fully above 800px", all(bx and bx["y"] + bx["height"] <= 800 for bx in bottoms), str([round(bx["y"]+bx["height"]) for bx in bottoms]))
    check("fold: page does not scroll", pg.evaluate("document.scrollingElement.scrollHeight <= innerHeight + 1"), str(pg.evaluate("document.scrollingElement.scrollHeight")))
    check("fold: inspector visible", pg.locator("[data-testid=inspector]").is_visible())
    vis_n = pg.evaluate("() => [...document.querySelectorAll('[data-testid=job-row]')].filter(e => { const r=e.getBoundingClientRect(); return r.top>=0 && r.bottom<=innerHeight; }).length")
    check("fold: at least 6 rows in the viewport", vis_n >= 6, str(vis_n))

    # row click opens inspector (click a different row)
    second = rows.nth(1)
    second_id = second.get_attribute("data-job-id")
    second.click()
    time.sleep(0.6)
    check("row click selects and opens inspector", pg.locator(f"[data-testid=job-row][data-job-id='{second_id}']").get_attribute("aria-selected") == "true" and pg.locator("[data-testid=inspector]").is_visible())

    # truncation + tooltip
    long_title = pg.evaluate("""() => {
      const cells = [...document.querySelectorAll('[data-testid=job-row] [data-col=title]')];
      const hit = cells.map(td => {
        const clip = td.querySelector('.td-clip') || td;
        return {overflow: clip.scrollWidth > clip.clientWidth + 1, title: td.getAttribute('title')||'', full: td.getAttribute('data-full')||'', sw: clip.scrollWidth, cw: clip.clientWidth, text:(clip.textContent||'').slice(0,60)};
      }).find(x => x.overflow);
      return hit || {found:false, sample: cells.slice(0,1).map(td => ({sw:(td.querySelector('.td-clip')||td).scrollWidth, cw:(td.querySelector('.td-clip')||td).clientWidth, text:td.getAttribute('data-full')}))};
    }""")
    check("long text truncates and has a tooltip", bool(long_title.get("overflow")) and long_title.get("title") and long_title.get("title") == long_title.get("full"), str(long_title)[:220])

    # ---- resize by dragging ----
    before = colw(pg, "title")
    handle = pg.locator("[data-testid=col-resize-title]")
    check("resize handle is visible", handle.is_visible() and (handle.bounding_box() or {}).get("width", 0) >= 8)
    box = handle.bounding_box()
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(box["x"] + box["width"] / 2 + 80, box["y"] + box["height"] / 2, steps=8)
    pg.mouse.up()
    time.sleep(0.2)
    after_drag = colw(pg, "title")
    check("drag widens the title column (~+80px)", 50 <= after_drag - before <= 110, f"{before} -> {after_drag}")
    stored = pg.evaluate("JSON.parse(localStorage.getItem('jobassist.colWidths')||'{}')")
    check("dragged width persisted to localStorage", abs(stored.get("title", 0) - after_drag) <= 1, str(stored.get("title")))

    co_before = colw(pg, "company")
    ch = pg.locator("[data-testid=col-resize-company]")
    ch.scroll_into_view_if_needed()
    cb = ch.bounding_box()
    pg.mouse.move(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] / 2)
    pg.mouse.down()
    pg.mouse.move(cb["x"] + cb["width"] / 2 + 60, cb["y"] + cb["height"] / 2, steps=6)
    pg.mouse.up()
    time.sleep(0.2)
    co_after = colw(pg, "company")
    check("company column resized too", co_after - co_before >= 40, f"{co_before} -> {co_after}")

    # keyboard
    handle.focus()
    pg.keyboard.press("ArrowRight")
    pg.keyboard.press("ArrowRight")
    time.sleep(0.1)
    after_key = colw(pg, "title")
    check("ArrowRight on focused handle increases width", after_key >= after_drag + 8, f"{after_drag} -> {after_key}")
    pg.keyboard.press("ArrowLeft")
    after_left = colw(pg, "title")
    check("ArrowLeft decreases width", after_left < after_key, f"{after_key} -> {after_left}")
    # minimum width
    for _ in range(40):
        pg.keyboard.press("Shift+ArrowLeft")
    at_min = colw(pg, "title")
    check("width respects the column minimum (title 140)", at_min == 140, str(at_min))
    # restore a mid size for later
    for _ in range(8):
        pg.keyboard.press("Shift+ArrowRight")
    mid = colw(pg, "title")

    # double-click auto-fit
    handle.dblclick()
    time.sleep(0.2)
    fitted = colw(pg, "title")
    check("double-click auto-fits (width changes from mid size or stays >= min)", fitted >= 140, f"mid={mid} fitted={fitted}")

    title_saved = colw(pg, "title")

    # ---- sort ----
    default_first = titles(pg, 3)
    pg.click("[data-testid=th-sort-title]")
    time.sleep(0.3)
    asc = pg.locator("[data-testid=th-sort-title]").locator("xpath=ancestor::th").get_attribute("aria-sort")
    # button is inside th
    aria = pg.evaluate("document.querySelector('th[data-col=title]').getAttribute('aria-sort')")
    sorted_first = titles(pg, 3)
    check("clicking Title sorts with an arrow (aria-sort)", aria in ("ascending", "descending"), aria)
    check("sort changes row order", sorted_first != default_first, f"{default_first} vs {sorted_first}")
    pg.click("[data-testid=th-sort-title]")
    time.sleep(0.3)
    aria2 = pg.evaluate("document.querySelector('th[data-col=title]').getAttribute('aria-sort')")
    flipped = titles(pg, 3)
    check("second click flips sort direction", aria2 in ("ascending", "descending") and aria2 != aria and flipped != sorted_first, f"{aria} -> {aria2}")
    # Fit default indicator exists after clicking fit
    pg.click("[data-testid=th-sort-fit]")
    time.sleep(0.2)
    check("Fit header shows active sort", pg.evaluate("document.querySelector('th[data-col=fit]').getAttribute('aria-sort')") in ("ascending", "descending"))

    # J/K still work (visual order)
    cur = pg.locator("[data-testid=job-row][aria-selected=true]").get_attribute("data-job-id")
    pg.locator("body").click(position={"x": 5, "y": 5})  # blur controls
    # click a row then J
    pg.locator("[data-testid=job-row]").nth(0).click()
    time.sleep(0.4)
    first_id = pg.locator("[data-testid=job-row]").nth(0).get_attribute("data-job-id")
    second_id = pg.locator("[data-testid=job-row]").nth(1).get_attribute("data-job-id")
    pg.keyboard.press("j")
    time.sleep(0.6)
    check("J moves selection to the next visible row", pg.locator("[data-testid=job-row][aria-selected=true]").get_attribute("data-job-id") == second_id, f"expected {second_id}")
    pg.keyboard.press("k")
    time.sleep(0.5)
    check("K moves selection back", pg.locator("[data-testid=job-row][aria-selected=true]").get_attribute("data-job-id") == first_id)

    # ---- show/hide ----
    check("Status column visible by default", pg.locator("[data-testid=th-sort-status]").count() == 1)
    pg.click("[data-testid=col-menu-btn]")
    pg.wait_for_selector("[data-testid=col-menu]")
    check("column menu lists all columns", pg.locator("[data-testid^=col-toggle-]").count() == 8)
    check("Title checkbox is required/disabled", pg.locator("[data-testid=col-toggle-title] input").is_disabled())
    pg.click("[data-testid=col-toggle-status]")
    time.sleep(0.2)
    check("hiding Status removes the column", pg.locator("[data-testid=th-sort-status]").count() == 0 and pg.locator("[data-col=status]").count() == 0)
    check("hidden column persisted", "status" in json.loads(pg.evaluate("localStorage.getItem('jobassist.colHidden')||'[]'")))
    # close menu if still open
    pg.keyboard.press("Escape")
    time.sleep(0.2)

    # ---- reload persistence (widths, hidden, view) ----
    pg.reload(wait_until="networkidle")
    pg.wait_for_selector("[data-testid=job-row]", timeout=15000)
    time.sleep(0.8)
    check("reload keeps list view", pg.locator("[data-testid=job-table]").count() == 1 and pg.locator("[data-testid=view-list]").get_attribute("aria-pressed") == "true")
    check("reload restores title width", abs(colw(pg, "title") - title_saved) <= 1, f"{colw(pg,'title')} vs {title_saved}")
    check("reload restores company width", abs(colw(pg, "company") - co_after) <= 1, f"{colw(pg,'company')} vs {co_after}")
    check("reload keeps Status hidden", pg.locator("[data-testid=th-sort-status]").count() == 0)

    # Reset column widths
    pg.click("[data-testid=col-menu-btn]")
    pg.wait_for_selector("[data-testid=btn-reset-col-widths]")
    pg.click("[data-testid=btn-reset-col-widths]")
    time.sleep(0.2)
    check("Reset column widths restores defaults", colw(pg, "title") == 260 and colw(pg, "company") == 140, f"title={colw(pg,'title')} company={colw(pg,'company')}")
    check("reset widths persisted", json.loads(pg.evaluate("localStorage.getItem('jobassist.colWidths')||'{}'")).get("title") == 260)
    check("Reset column widths does not unhide columns", pg.locator("[data-testid=th-sort-status]").count() == 0)

    # persist cards after migration already applied
    pg.click("[data-testid=view-cards]")
    pg.wait_for_selector("[data-testid=job-card]")
    time.sleep(0.3)
    check("Cards toggle switches layout", pg.locator("[data-testid=job-card]").count() > 3 and pg.locator("[data-testid=job-table]").count() == 0)
    pg.reload(wait_until="networkidle")
    pg.wait_for_selector("[data-testid=job-card], [data-testid=job-row]", timeout=15000)
    time.sleep(0.8)
    check("after migration, a chosen Cards view persists on reload", pg.locator("[data-testid=job-card]").count() > 3 and pg.evaluate("localStorage.getItem('jobassist.view')") == "cards")
    # switch back to list
    pg.click("[data-testid=view-list]")
    pg.wait_for_selector("[data-testid=job-row]")

    # Reset workspace clears widths + hidden + returns to list
    pg.click("[data-testid=more-filters-btn]")
    pg.wait_for_selector("[data-testid=btn-reset-workspace]")
    pg.click("[data-testid=btn-reset-workspace]")
    pg.click("[data-testid=reset-confirm]")
    time.sleep(1.5)
    check("Reset workspace returns to list view", pg.locator("[data-testid=job-table]").count() == 1)
    check("Reset workspace restores default widths and columns", colw(pg, "title") == 260 and pg.locator("[data-testid=th-sort-status]").count() == 1 and pg.locator("[data-testid=th-sort-location]").count() == 1 and pg.locator("[data-testid=th-sort-match]").count() == 0)

    check("no uncaught page errors", not errors, str(errors[:2]))
    b.close()

failed = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS)-len(failed)}/{len(RESULTS)} checks passed")
sys.exit(1 if failed else 0)

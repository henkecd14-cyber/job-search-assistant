"""Round 3 browser checks (Playwright, real running app, nothing is sent anywhere).
Usage: .venv/bin/python scripts/ui_checks_round3.py"""
import csv, io, json, re, sys, time
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:3010"
RESULTS = []

def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

LUM = """
(sels) => {
  const parse = c => { const m = c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const p = m[1].split(',').map(x=>parseFloat(x)); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
  const lin = v => { v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); };
  const L = c => 0.2126*lin(c.r)+0.7152*lin(c.g)+0.0722*lin(c.b);
  const bgOf = el => { let layers=[]; while (el) { const c = parse(getComputedStyle(el).backgroundColor); if (c && c.a>0) { layers.push(c); if (c.a>=1) break; } el = el.parentElement; }
    let base = {r:255,g:255,b:255}; if (!layers.length || layers[layers.length-1].a<1) base = parse(getComputedStyle(document.body).backgroundColor) || base; if (base.a===0) base={r:255,g:255,b:255};
    for (let i=layers.length-1;i>=0;i--) { const c=layers[i]; base = {r:c.r*c.a+base.r*(1-c.a), g:c.g*c.a+base.g*(1-c.a), b:c.b*c.a+base.b*(1-c.a)}; } return base; };
  const out = [];
  for (const s of sels) { const el = document.querySelector(s); if (!el) { out.push([s,null]); continue; }
    const fg = parse(getComputedStyle(el).color); const bg = bgOf(el);
    const a = fg.a; const f = {r:fg.r*a+bg.r*(1-a), g:fg.g*a+bg.g*(1-a), b:fg.b*a+bg.b*(1-a)};
    const l1 = L(f), l2 = L(bg); const r = (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05); out.push([s, Math.round(r*100)/100]); }
  return out;
}"""

CONTRAST_SELS = [
    "[data-testid=tl-count]", ".tl-evidence", ".tl-text", ".tl-src", ".tl-month-h", ".tl-gb", ".tl-need", ".chip.tl-hl", ".tl-group", ".tl-link",
    "[data-testid=tl-event] .tl-kind", ".tl-dates label", ".sev-badge.high", ".sev-badge.medium", ".sev-badge.low", ".warn-title",
    ".job-card .title", ".job-card .meta", ".insp-tabs button", ".insp-tabs button.on", ".kpi-label", ".brand-sub", ".feed-count-text",
]

def open_more(pg):
    if not pg.locator("[data-testid=more-filters]").count() or not pg.locator("[data-testid=more-filters]").is_visible():
        pg.click("[data-testid=more-filters-btn]")
        pg.wait_for_selector("[data-testid=more-filters]")

def pick(pg, sel):
    pg.locator("[data-testid='job-card']", has_text=sel).first.click()
    time.sleep(0.6)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
    pg = ctx.new_page()
    pg.add_init_script("if(!sessionStorage.getItem('seeded')){localStorage.setItem('jobassist.theme','dark');sessionStorage.setItem('seeded','1')}")
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_selector("[data-testid=job-row], [data-testid=job-card]")
    if pg.locator("[data-testid=view-cards]").count():
        pg.click("[data-testid=view-cards]")
        pg.wait_for_selector("[data-testid=job-card]")

    # ---- a11y roles ----
    check("feed is a listbox", pg.locator("[data-testid=job-feed][role=listbox]").count() == 1)
    n_opt = pg.locator("[data-testid=job-card][role=option]").count()
    check("cards are options", n_opt == pg.locator("[data-testid=job-card]").count() and n_opt > 3, f"{n_opt}")
    check("exactly one aria-selected=true", pg.locator("[data-testid=job-card][aria-selected=true]").count() == 1)
    check("one card tabbable (roving)", pg.locator("[data-testid=job-card][tabindex='0']").count() == 1)

    # ---- fold at 1280x800 ----
    pick(pg, "Addepar")
    cards = pg.locator("[data-testid=job-card]")
    bottoms = [cards.nth(i).bounding_box() for i in range(4)]
    check("fold: 4 cards fully above 800px", all(bx and bx["y"] + bx["height"] <= 800 for bx in bottoms), str([round(bx["y"] + bx["height"]) for bx in bottoms]))
    check("fold: page does not scroll", pg.evaluate("document.scrollingElement.scrollHeight <= innerHeight + 1"), str(pg.evaluate("document.scrollingElement.scrollHeight")))
    check("fold: inspector visible", pg.locator("[data-testid=inspector]").is_visible())

    # ---- announcement ----
    live = pg.locator("[data-testid=live-region]").inner_text()
    check("aria-live announces selection", re.fullmatch(r"Addepar selected\. Fit score \d+\.\d\.", live) is not None, live)

    # ---- timeline tab ----
    pg.click("[data-testid=tab-timeline]")
    pg.wait_for_selector("[data-testid=tl-event]")
    total = int(re.search(r"of (\d+)", pg.locator("[data-testid=tl-count]").inner_text()).group(1))
    check("timeline has events", total > 10, str(total))
    months = pg.locator("[data-testid=tl-months] section").evaluate_all("els => els.map(e => e.dataset.testid.replace('tl-month-',''))")
    check("months newest first", months == sorted(months, reverse=True) and len(months) > 2, str(months[:4]))
    check("highlights job-required skills", pg.locator("[data-testid=tl-event][data-match='1']").count() > 0)
    ev = pg.locator("[data-testid=tl-evidence]")
    if "Method:" not in ev.inner_text():
        pg.click("[data-testid=fold-tl-method-toggle]")
        time.sleep(0.2)
    check("evidence coverage line + method", "Method:" in ev.inner_text() and "of this job" in ev.inner_text())
    check("no confidence percent invented", "%" not in pg.locator("[data-testid=tl-evidence]").inner_text() or "confidence" not in pg.locator("[data-testid=tl-evidence]").inner_text().lower())
    # filters
    pg.fill("[data-testid=tl-search]", "python")
    time.sleep(0.6)
    c1 = int(re.search(r"^(\d+) of", pg.locator("[data-testid=tl-count]").inner_text()).group(1))
    check("search narrows", 0 < c1 < total, f"{c1}/{total}")
    pg.click("[data-testid=tl-group-AI]")
    time.sleep(0.5)
    c2 = int(re.search(r"^(\d+) of", pg.locator("[data-testid=tl-count]").inner_text()).group(1))
    check("group chip narrows/keeps", 0 < c2 <= c1, f"{c2}")
    check("group chip aria-pressed", pg.locator("[data-testid=tl-group-AI]").get_attribute("aria-pressed") == "true")
    pg.fill("[data-testid=tl-start]", "2026-01")
    time.sleep(0.5)
    c3 = int(re.search(r"^(\d+) of", pg.locator("[data-testid=tl-count]").inner_text()).group(1))
    check("start month filter applies", c3 <= c2, f"{c3}")

    # ---- CSV download of the filtered timeline ----
    with pg.expect_download() as dl:
        pg.click("[data-testid=tl-export]")
    d = dl.value
    path = d.path()
    raw = open(path, "rb").read()
    check("csv: filename pattern", re.fullmatch(r"addepar-timeline-\d{4}-\d{2}-\d{2}\.csv", d.suggested_filename) is not None, d.suggested_filename)
    check("csv: UTF-8 BOM", raw.startswith(b"\xef\xbb\xbf"))
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    meta = {r[0]: r[1] for r in rows[:4] if len(r) >= 2}
    check("csv: metadata rows", set(meta) >= {"Role", "Company", "Fit score", "Export date"} and meta.get("Company") == "Addepar", str(meta))
    hdr_i = next(i for i, r in enumerate(rows) if r[:1] == ["Date"])
    check("csv: header columns", rows[hdr_i] == ["Date", "Skill", "Skill group", "Event", "Source"], str(rows[hdr_i]))
    data_rows = [r for r in rows[hdr_i + 1:] if r]
    check("csv: row count equals filtered count", len(data_rows) == c3, f"{len(data_rows)} vs {c3}")
    check("csv: every row has 5 cells", all(len(r) == 5 for r in data_rows))
    check("csv: CRLF line endings", b"\r\n" in raw)
    pg.screenshot(path="/tmp/tl_filtered.png")

    # ---- warnings tab ----
    pg.click("[data-testid=tab-warnings]")
    pg.wait_for_selector("[data-testid=warn-card]")
    check("warnings start collapsed", pg.locator("[data-testid=warn-body]").count() == 0)
    check("severity badges present", pg.locator("[data-testid=sev-badge]").count() == pg.locator("[data-testid=warn-card]").count())
    pg.locator("[data-testid=warn-toggle]").first.click()
    check("warning expands (aria-expanded)", pg.locator("[data-testid=warn-toggle]").first.get_attribute("aria-expanded") == "true" and pg.locator("[data-testid=warn-body]").count() == 1)
    pg.locator("[data-testid=warn-toggle]").first.focus()
    pg.keyboard.press("Space")  # space on a button must toggle the card, not the inspector
    check("space toggles card, inspector stays", pg.locator("[data-testid=warn-body]").count() == 0 and pg.locator("[data-testid=inspector]").is_visible())
    pg.keyboard.press("Enter")
    check("enter re-expands card", pg.locator("[data-testid=warn-body]").count() == 1)

    # ---- gap filter + second job for persistence ----
    if not pg.locator("[data-testid=more-filters]").is_visible():
        pg.click("[data-testid=more-filters-btn]")
        pg.wait_for_selector("[data-testid=more-filters]")
    pg.locator("[data-testid^=gap-pill-]").first.click()
    time.sleep(0.8)
    gap_label = pg.locator("[data-testid=active-gap]").inner_text()
    check("gap filter active", ("Filtered by missing skill" in gap_label) or ("Missing:" in gap_label), gap_label)
    sel_id = pg.locator("[data-testid=job-card][aria-selected=true]").get_attribute("data-job-id")
    tl_tab_before = "timeline"
    # go back to timeline tab to persist tab = timeline; selection persisted automatically
    pg.click("[data-testid=tab-timeline]")
    pg.wait_for_selector("[data-testid=tl-event]")
    time.sleep(0.4)
    ls = pg.evaluate("Object.fromEntries(Object.entries(localStorage).filter(([k])=>k.startsWith('jobassist.')))")
    check("localStorage written", all(k in ls for k in ["jobassist.ws.sel", "jobassist.ws.gap", "jobassist.ws.tab", "jobassist.timeline", "jobassist.warnExpanded"]), str(sorted(ls)))
    pg.reload(wait_until="networkidle")
    pg.wait_for_selector("[data-testid=tl-event]", timeout=15000)
    time.sleep(0.8)
    check("reload restores tab", pg.locator("[data-testid=tab-timeline][aria-selected=true]").count() == 1)
    check("reload restores gap filter", ("Missing:" in (pg.locator("[data-testid=active-gap]").inner_text() if pg.locator("[data-testid=active-gap]").count() else "") or "Filtered by missing skill" in (pg.locator("[data-testid=active-gap]").inner_text() if pg.locator("[data-testid=active-gap]").count() else "")))
    check("reload restores selected job", pg.locator("[data-testid=job-card][aria-selected=true]").count() == 1 and pg.locator("[data-testid=job-card][aria-selected=true]").get_attribute("data-job-id") == sel_id, sel_id)
    check("reload restores timeline search", pg.input_value("[data-testid=tl-search]") == "python")
    check("reload restores timeline start month", pg.input_value("[data-testid=tl-start]") == "2026-01")
    check("reload restores timeline group chip", pg.locator("[data-testid=tl-group-AI]").get_attribute("aria-pressed") == "true")
    pg.click("[data-testid=tab-warnings]")
    pg.wait_for_selector("[data-testid=warn-card]")
    check("reload restores expanded warning", pg.locator("[data-testid=warn-body]").count() >= 1 or pg.locator("[data-testid=warn-card]").count() == 0)

    # ---- Escape: inspector first, then gap filter ----
    pg.locator("body").click(position={"x": 5, "y": 5})
    pg.keyboard.press("Escape")
    time.sleep(0.3)
    check("Esc #1 closes inspector, gap kept", pg.locator("[data-testid=inspector]").count() == 0 and pg.locator("[data-testid=active-gap]").count() == 1)
    pg.keyboard.press("Escape")
    time.sleep(0.8)
    check("Esc #2 clears gap filter", pg.locator("[data-testid=active-gap]").count() == 0)
    check("gap cleared from localStorage", pg.evaluate("localStorage.getItem('jobassist.ws.gap')") is None)

    # ---- Enter selects focused card + announcement ----
    pg.wait_for_selector("[data-testid=job-row], [data-testid=job-card]")
    cards = pg.locator("[data-testid=job-card]")
    target = cards.nth(1)
    target_id = target.get_attribute("data-job-id")
    target.focus()
    pg.keyboard.press("Enter")
    time.sleep(1.0)
    check("Enter selects focused card", pg.locator(f"[data-testid=job-card][data-job-id='{target_id}']").get_attribute("aria-selected") == "true")
    check("Enter reopens inspector", pg.locator("[data-testid=inspector]").is_visible())
    live = pg.locator("[data-testid=live-region]").inner_text()
    check("announcement format", re.fullmatch(r".+ selected\. Fit score \d+\.\d\.", live) is not None, live)
    check("selected card scrolled into view", pg.evaluate("(id)=>{const r=document.querySelector(`[data-job-id='${id}']`).getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}", target_id))
    pg.keyboard.press("ArrowDown")
    time.sleep(0.8)
    check("ArrowDown moves selection", pg.locator(f"[data-testid=job-card][data-job-id='{target_id}']").get_attribute("aria-selected") == "false")

    # ---- empty states ----
    pg.click("[data-testid=tab-timeline]")
    pg.wait_for_selector("[data-testid=tl-search]")
    pg.fill("[data-testid=tl-search]", "zzzzqqqq")
    time.sleep(0.6)
    check("timeline empty state (no matches)", pg.locator("[data-testid=tl-empty-filtered]").is_visible())
    check("export disabled when no events", pg.locator("[data-testid=tl-export]").get_attribute("aria-disabled") == "true")
    pg.click("[data-testid=tl-reset]") if pg.locator("[data-testid=tl-reset]").is_enabled() else None
    time.sleep(0.5)
    check("Reset timeline filters clears all", pg.input_value("[data-testid=tl-search]") == "" and pg.input_value("[data-testid=tl-start]") == "" and pg.locator("[data-testid=tl-group-AI]").get_attribute("aria-pressed") == "false")
    check("reset timeline persisted", json.loads(pg.evaluate("localStorage.getItem('jobassist.timeline')")) == {"q": "", "start": "", "end": "", "groups": []})

    # ---- reset workspace dialog ----
    pg.fill("[data-testid=tl-search]", "claims")
    open_more(pg); pg.click("[data-testid=btn-reset-workspace]")
    check("reset dialog opens (alertdialog)", pg.locator("[data-testid=reset-dialog][role=alertdialog]").is_visible())
    pg.keyboard.press("Escape")
    time.sleep(0.2)
    check("Esc cancels reset dialog", pg.locator("[data-testid=reset-dialog]").count() == 0 and pg.evaluate("localStorage.getItem('jobassist.ws.tab')") == "timeline")
    open_more(pg); pg.click("[data-testid=btn-reset-workspace]")
    pg.click("[data-testid=reset-cancel]")
    check("Cancel keeps state", pg.evaluate("localStorage.getItem('jobassist.ws.tab')") == "timeline")
    open_more(pg); pg.click("[data-testid=btn-reset-workspace]")
    pg.click("[data-testid=reset-confirm]")
    time.sleep(1.5)
    ls = pg.evaluate("Object.fromEntries(Object.entries(localStorage).filter(([k])=>k.startsWith('jobassist.')))")
    check("confirm clears saved workspace keys", not any(k in ls for k in ["jobassist.ws.gap", "jobassist.warnExpanded"]) and ls.get("jobassist.ws.tab") in (None, "overview"), str(sorted(ls)))
    check("reset returns to Overview + a selection", pg.locator("[data-testid=tab-overview][aria-selected=true]").count() == 1 and (pg.locator("[data-testid=job-card][aria-selected=true]").count() + pg.locator("[data-testid=job-row][aria-selected=true]").count()) == 1)
    check("theme preference kept after reset", ls.get("jobassist.theme") == "dark")

    # ---- contrast (dark then light) ----
    def contrast(label):
        pg.click("[data-testid=tab-timeline]"); pg.wait_for_selector("[data-testid=tl-event]")
        res = pg.evaluate(LUM, CONTRAST_SELS)
        pg.click("[data-testid=tab-warnings]"); pg.wait_for_selector("[data-testid=warn-card]")
        res2 = pg.evaluate(LUM, [".sev-badge.high", ".sev-badge.medium", ".sev-badge.low", ".warn-title"])
        allr = {k: v for k, v in res + res2 if v is not None}
        low = {k: v for k, v in allr.items() if v < 4.5}
        check(f"contrast AA {label}: all sampled text >= 4.5:1", not low, f"min={min(allr.values())} n={len(allr)} low={low}")
        return allr
    dark = contrast("dark")
    pg.click("[data-testid=theme-toggle]") if pg.locator("[data-testid=theme-toggle]").count() else pg.evaluate("document.documentElement.classList.remove('dark')")
    time.sleep(0.4)
    light = contrast("light")
    json.dump({"dark": dark, "light": light}, open("/workspace/job-assistant/state/contrast_round3.json", "w"), indent=1)
    pg.evaluate("document.documentElement.classList.add('dark')")

    # ---- tablet / mobile ----
    for w, h, name in [(820, 1180, "tablet"), (390, 844, "mobile")]:
        pg.set_viewport_size({"width": w, "height": h})
        pg.goto(URL, wait_until="networkidle")
        pg.wait_for_selector("[data-testid=job-row], [data-testid=job-card]")
        time.sleep(0.8)
        ov = pg.evaluate("document.scrollingElement.scrollWidth - innerWidth")
        check(f"{name}: no horizontal overflow", ov <= 1, str(ov))
        fb = pg.locator(".feed-col").bounding_box(); ib = pg.locator("[data-testid=inspector]").bounding_box()
        check(f"{name}: inspector stacked below feed", ib["y"] >= fb["y"] + fb["height"] - 2 and abs(ib["x"] - fb["x"]) < 40, f"feed y={fb['y']:.0f}+{fb['height']:.0f} insp y={ib['y']:.0f}")
        if name == "mobile":
            small = pg.evaluate("""() => [...document.querySelectorAll('button, a.btn, input, select, [role=tab], [role=option]')]
              .filter(e => e.offsetParent !== null && !e.closest('.sr-only')).map(e => { const r = e.getBoundingClientRect(); return [e.dataset.testid || e.className || e.tagName, Math.round(r.width), Math.round(r.height)]; })
              .filter(x => x[2] < 44 || x[1] < 44)""")
            check("mobile: >=44px touch targets (buttons/inputs/tabs/cards)", not small, str(small[:8]) + f" ({len(small)})")
            pg.click("[data-testid=tab-timeline]")
            pg.wait_for_selector("[data-testid=tl-event]")
            small = pg.evaluate("""() => [...document.querySelectorAll('[data-testid=tab-panel-timeline] button, [data-testid=tab-panel-timeline] input, [data-testid=tab-panel-timeline] a')]
              .filter(e => e.offsetParent !== null).map(e => { const r = e.getBoundingClientRect(); return [e.dataset.testid || e.tagName, Math.round(r.width), Math.round(r.height)]; }).filter(x => x[2] < 44)""")
            check("mobile: timeline controls >=44px tall", not small, str(small[:8]))
    check("no uncaught page errors", not errors, str(errors[:2]))
    b.close()

failed = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
sys.exit(1 if failed else 0)

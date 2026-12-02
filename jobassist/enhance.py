"""Slice-A follow-ons: learn-from-choices, watchlist, gap tracker, pay estimates,
daily digest (local PDF only), follow-up dates, recruiter-email matching.

None of these send email, submit applications, or set status=applied.
"""
from .owner import owner
import json, re, statistics
from collections import Counter, defaultdict
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from .normalize import norm_company, norm_title
from .skills import TAXONOMY

DEFAULT_WATCHLIST = ["Addepar", "SS&C", "BlackRock", "Advent"]
DEFAULT_WEIGHTS = {"skills": 0.40, "semantic": 0.30, "title": 0.20, "pay": 0.10}
# grades used as eval labels when she has made a decision
TRACKER_GRADE = {
    "interested": 3, "drafted": 3, "applied": 3, "interview": 3, "offer": 3,
    "skipped": 1, "rejected": 1, "viewed": 2,
}


def watchlist_hit(company, watchlist):
    """Return the matching watchlist term, or None. 'Advent' does not match AdventHealth."""
    c = norm_company(company) + " " + re.sub(r"[^a-z0-9&]+", " ", (company or "").lower())
    for term in watchlist or []:
        t = (term or "").strip()
        if not t:
            continue
        tl = t.lower()
        if tl == "advent":
            if re.search(r"\badvent\b", company or "", re.I) and not re.search(r"advent\s*(health|ist)", company or "", re.I):
                return t
            continue
        if tl in c or tl in (company or "").lower():
            return t
    return None


def watchlist_boost(company, watchlist, points=6):
    hit = watchlist_hit(company, watchlist)
    return (points if hit else 0), hit


# ---------- 1. learn from Interested / Skip ----------
def tracker_labels(conn):
    """job_id -> grade from her tracker (not assistant-made labels)."""
    rows = conn.execute("SELECT job_id, status FROM applications WHERE status = ANY(%s)", (list(TRACKER_GRADE),)).fetchall()
    return {r["job_id"]: TRACKER_GRADE[r["status"]] for r in rows}


def learn_weights(conn, prior=None):
    """Adjust ranking weights from Interested vs Skip. Needs at least 2 of each.
    Blends 70% prior + 30% empirical lift so a few clicks can't swing the score wildly."""
    prior = dict(prior or DEFAULT_WEIGHTS)
    rows = conn.execute("""
        SELECT a.status, j.fit FROM jobs j JOIN applications a ON a.job_id=j.id
        WHERE a.status IN ('interested','drafted','applied','interview','offer','skipped')
          AND j.fit ? 'components'""").fetchall()
    pos = [r["fit"]["components"] for r in rows if r["status"] != "skipped"]
    neg = [r["fit"]["components"] for r in rows if r["status"] == "skipped"]
    if len(pos) < 2 or len(neg) < 2:
        return prior, {"learned": False, "reason": f"need at least 2 interested and 2 skipped (have {len(pos)} / {len(neg)})",
                       "n_interested": len(pos), "n_skipped": len(neg)}
    def mean(rs, k):
        vals = [float(r.get(k) or 0) for r in rs]
        return sum(vals) / len(vals)
    empirical = {}
    lifts = {}
    for k in DEFAULT_WEIGHTS:
        lifts[k] = mean(pos, k) - mean(neg, k)
        empirical[k] = max(0.04, prior[k] * (1 + max(-0.5, min(0.8, lifts[k]))))
    z = sum(empirical.values()) or 1
    empirical = {k: round(v / z, 3) for k, v in empirical.items()}
    # fix rounding so weights sum to 1
    empirical["pay"] = round(1 - sum(v for k, v in empirical.items() if k != "pay"), 3)
    blended = {k: round(0.7 * prior[k] + 0.3 * empirical[k], 3) for k in DEFAULT_WEIGHTS}
    blended["pay"] = round(1 - sum(v for k, v in blended.items() if k != "pay"), 3)
    return blended, {"learned": True, "n_interested": len(pos), "n_skipped": len(neg), "lifts": {k: round(v, 3) for k, v in lifts.items()},
                     "empirical": empirical, "blended": blended}


def apply_learned_weights(conn, weights):
    """Re-total every job with the new weights. Does not fetch or change statuses."""
    from psycopg.types.json import Jsonb
    from .score import W
    rows = conn.execute("SELECT id, fit, fit_score, company FROM jobs WHERE fit ? 'components'").fetchall()
    n = 0
    for r in rows:
        fit = dict(r["fit"] or {})
        comps = fit.get("components") or {}
        if not comps:
            continue
        fit["weights"] = weights
        raw = 100 * sum(weights[k] * float(comps.get(k) or 0) for k in ("skills", "semantic", "title", "pay"))
        penalties = sum(p["points"] for p in fit.get("penalties") or [])
        boost = int((fit.get("watchlist") or {}).get("boost") or 0)
        total = round(max(0.0, min(100.0, raw - penalties + boost)), 1)
        conn.execute("UPDATE jobs SET fit=%s, fit_score=%s WHERE id=%s", (Jsonb(fit), total, r["id"]))
        n += 1
    return n


# ---------- 3. gap tracker ----------
def gap_report(conn, min_score=70, limit=15):
    rows = conn.execute("""
        SELECT id, title, company, fit_score, fit FROM jobs
        WHERE filter_pass AND fit_score >= %s""", (min_score,)).fetchall()
    counts = Counter(); examples = defaultdict(list)
    for r in rows:
        for g in (r["fit"] or {}).get("gaps") or []:
            skill = g["skill"] if isinstance(g, dict) else g
            counts[skill] += 1
            if len(examples[skill]) < 3:
                examples[skill].append({"id": r["id"], "title": r["title"], "company": r["company"], "fit_score": float(r["fit_score"])})
    out = []
    from .skills import TAXONOMY, matrix_meta
    for s, n in counts.most_common(limit):
        category, action = matrix_meta(s)
        out.append({"skill": s, "status": TAXONOMY.get(s, ("GAP",))[0], "n": n, "of": len(rows),
                    "share": round(n / len(rows), 3) if rows else 0, "examples": examples[s],
                    "category": category, "action": action})
    return {"min_score": min_score, "jobs": len(rows), "gaps": out}


# ---------- 4. pay estimates ----------
def _median(vals):
    vals = sorted(vals)
    return statistics.median(vals) if vals else None


def estimate_pay_for(job, comparables):
    """comparables: list of (title, track, employment, pay_annual, pay_unit, pay_max)."""
    title, track, emp = norm_title(job["title"]), job.get("track") or "none", job.get("employment")
    close = []
    for c in comparables:
        if c["id"] == job["id"] or not c.get("pay_annual"):
            continue
        same_track = (c.get("track") or "none") == track or track in (c.get("track") or "") or (c.get("track") or "") in track
        title_r = SequenceMatcher(None, title, norm_title(c["title"])).ratio()
        if title_r >= 0.55 and same_track:
            close.append((title_r + (0.1 if c.get("employment") == emp else 0), c))
    if len(close) < 2:
        # fall back: same track, any title vaguely related, or same first two title tokens
        tokens = set(title.split())
        for c in comparables:
            if c["id"] == job["id"] or not c.get("pay_annual"):
                continue
            if (c.get("track") or "none") == track and (tokens & set(norm_title(c["title"]).split())):
                close.append((0.4, c))
    close.sort(key=lambda x: -x[0])
    picked = [c for _, c in close[:12]]
    if not picked:
        return None
    med = _median([float(c["pay_annual"]) for c in picked])
    units = Counter(c.get("pay_unit") or "year" for c in picked)
    unit = units.most_common(1)[0][0]
    return {"annual": int(round(med)), "unit": unit, "n": len(picked),
            "basis": f"median of {len(picked)} similar {track if track != 'none' else ''} roles"}


def apply_pay_estimates(conn):
    paid = conn.execute("SELECT id, title, track, employment, pay_annual, pay_unit, pay_max FROM jobs WHERE pay_annual IS NOT NULL").fetchall()
    missing = conn.execute("SELECT id, title, track, employment, pay_annual FROM jobs WHERE pay_max IS NULL").fetchall()
    n = 0
    for job in missing:
        est = estimate_pay_for(job, paid)
        if not est:
            continue
        conn.execute("UPDATE jobs SET pay_estimate=%s, pay_estimate_unit=%s, pay_estimate_n=%s WHERE id=%s",
                     (est["annual"], est["unit"], est["n"], job["id"]))
        n += 1
    return {"estimated": n, "missing": len(missing)}


# ---------- 7. recruiter inbox matching (read-only snapshots) ----------
def recruiter_index(conn):
    rows = conn.execute("""
        SELECT j.id, j.title, j.company, j.canonical_url, s.source_id, s.url
        FROM jobs j JOIN job_sightings s ON s.job_id=j.id
        WHERE s.source = 'dice_gmail'""").fetchall()
    return rows


def match_recruiters(conn, job):
    """Link a posting to saved Dice recruiter emails (read-only)."""
    recs = recruiter_index(conn)
    out, seen = [], set()
    # already attached via sightings / same id
    for r in recs:
        if r["id"] == job["id"]:
            out.append({"job_id": r["id"], "email_id": r["source_id"], "title": r["title"], "company": r["company"],
                        "url": r["url"], "how": "same record"})
            seen.add(r["source_id"])
    jc, jt = norm_company(job.get("company") or ""), norm_title(job.get("title") or "")
    for r in recs:
        if r["source_id"] in seen:
            continue
        rc, rt = norm_company(r["company"] or ""), norm_title(r["title"] or "")
        company_ok = jc and rc and (jc == rc or jc in rc or rc in jc)
        # skip generic recruiter placeholder companies
        if rc.startswith("recruiter") or jc.startswith("recruiter"):
            company_ok = False
        title_ok = jt and rt and SequenceMatcher(None, jt, rt).ratio() >= 0.72
        if company_ok and title_ok:
            out.append({"job_id": r["id"], "email_id": r["source_id"], "title": r["title"], "company": r["company"],
                        "url": r["url"], "how": "company + title"})
            seen.add(r["source_id"])
        elif title_ok and len(jt.split()) >= 4:  # only distinctive titles, not generic "AI Architect"
            out.append({"job_id": r["id"], "email_id": r["source_id"], "title": r["title"], "company": r["company"],
                        "url": r["url"], "how": "similar title"})
            seen.add(r["source_id"])
    return out


# ---------- 5. daily digest (local PDF, never emailed) ----------
def _esc(text):
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _annualize(pay_max, pay_unit):
    if pay_max is None:
        return None
    v = float(pay_max)
    if (pay_unit or "year") == "hour":
        return v * 2080.0, True
    return v, False


def digest_jobs(conn, today=None, limit=10):
    today = today or date.today()
    new = conn.execute("""
        SELECT j.*, a.status FROM jobs j JOIN applications a ON a.job_id=j.id
        WHERE j.filter_pass AND j.first_seen::date = %s
        ORDER BY j.fit_score DESC LIMIT %s""", (today, limit)).fetchall()
    # Prefer truly-new postings when there are enough; otherwise fall back to the current top matches.
    if len(new) >= 5:
        scope = "new"
    else:
        new = conn.execute("""
            SELECT j.*, a.status FROM jobs j JOIN applications a ON a.job_id=j.id
            WHERE j.filter_pass ORDER BY j.fit_score DESC LIMIT %s""", (limit,)).fetchall()
        scope = "top"
    return new, scope


def digest_summary(conn, rows, cfg, today=None):
    """Real counts from the DB. Nothing is invented."""
    today = today or date.today()
    totals = conn.execute("""
        SELECT count(*) AS scanned,
               count(*) FILTER (WHERE filter_pass) AS passing,
               count(*) FILTER (WHERE first_seen::date = %s) AS first_seen_today,
               count(*) FILTER (WHERE first_seen::date < %s) AS first_seen_earlier,
               count(*) FILTER (WHERE filter_pass AND track = 'A') AS track_a,
               count(*) FILTER (WHERE filter_pass AND track = 'B') AS track_b,
               count(*) FILTER (WHERE filter_pass AND track = 'A+B') AS track_ab,
               count(*) FILTER (WHERE filter_pass AND on_watchlist) AS watch_passing
        FROM jobs""", (today, today)).fetchone()
    earlier = totals["first_seen_earlier"]
    seen_today = totals["first_seen_today"]
    if earlier == 0:
        new_short = "all jobs first seen today (first day of records)"
        new_detail = (f"{seen_today} jobs were first seen today, and none were seen on an earlier day — "
                      "this is the first day of records, so 'new since yesterday' is the full set, not a daily increment.")
    else:
        new_short = f"{seen_today} new since yesterday"
        new_detail = f"{seen_today} jobs first seen today, {earlier} from earlier days."

    listed, estimated, none = 0, 0, 0
    annuals, hourly_n = [], 0
    watch_top = 0
    for r in rows:
        if r.get("on_watchlist"):
            watch_top += 1
        if r.get("pay_max") is not None:
            listed += 1
            ann, was_hr = _annualize(r["pay_max"], r.get("pay_unit"))
            if ann is not None:
                annuals.append(ann)
                if was_hr:
                    hourly_n += 1
        elif r.get("pay_estimate"):
            estimated += 1
        else:
            none += 1
    if annuals:
        lo, hi, mid = min(annuals), max(annuals), statistics.median(annuals)
        hr_note = f", including {hourly_n} hourly converted at 2,080 hours/year" if hourly_n else ""
        pay_range = (f"${lo/1000:.0f}k–${hi/1000:.0f}k annualized (median ${mid/1000:.0f}k; "
                     f"{listed} listed{hr_note}; {estimated} estimated" +
                     (f"; {none} with no pay figure)" if none else ")"))
    else:
        pay_range = (f"no listed salaries in this shortlist ({estimated} estimated, {none} with no pay figure)"
                     if (estimated or none) else "no pay figures in this shortlist")

    gaps = gap_report(conn, min_score=70)
    top_gaps = [g["skill"] for g in (gaps.get("gaps") or [])[:3]]
    gaps_line = ", ".join(top_gaps) if top_gaps else "none in the current high-fit set"

    w = (getattr(cfg, "rank_weights", None) or DEFAULT_WEIGHTS)
    def pct(k):
        return f"{int(round(float(w[k]) * 100))}%"
    fit_line = (f"Fit (0–100) is {pct('skills')} tools you already have versus the posting, "
                f"{pct('semantic')} similarity to your resume and builds, {pct('title')} title/track match, "
                f"and {pct('pay')} pay, minus penalties (clearance, junior, PhD required, listing-only), "
                "plus a small boost if the company is on your watchlist.")

    return {
        "scanned": totals["scanned"],
        "passing": totals["passing"],
        "first_seen_today": seen_today,
        "first_seen_earlier": earlier,
        "new_short": new_short,
        "new_detail": new_detail,
        "track_a": totals["track_a"],
        "track_b": totals["track_b"],
        "track_ab": totals["track_ab"],
        "watch_passing": totals["watch_passing"],
        "watch_top": watch_top,
        "listed": listed,
        "estimated": estimated,
        "unlisted": none,
        "pay_range": pay_range,
        "top_gaps": top_gaps,
        "gaps_line": gaps_line,
        "fit_line": fit_line,
        "n": len(rows),
    }


def write_digest_pdf(conn, cfg, out_path=None):
    """Write a local PDF. There is no email or send path."""
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.lib.colors import HexColor, white, black
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    rows, _scope = digest_jobs(conn)
    summary = digest_summary(conn, rows, cfg)
    today = date.today()
    day = today.isoformat()
    nice = today.strftime("%b %-d, %Y")  # e.g. Dec 2, 2026
    out_dir = Path(cfg.state_dir) / "digests"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = Path(out_path) if out_path else out_dir / f"digest_{day}.pdf"

    pdfmetrics.registerFont(TTFont("Inter", "/home/box/.local/share/fonts/Inter-Regular.ttf"))
    pdfmetrics.registerFont(TTFont("Inter-Bold", "/home/box/.local/share/fonts/Inter-Bold.ttf"))
    pdfmetrics.registerFont(TTFont("PlexSerif-Bold", "/usr/share/fonts/truetype/sand-box/google/IBM Plex Serif/IBMPlexSerif-Bold.ttf"))
    NAVY, NAVY_DARK, GOLD = HexColor("#1B365D"), HexColor("#12243F"), HexColor("#C4A35A")
    MUTED, INK, BOX, RULE = HexColor("#4A5560"), HexColor("#1A1A1A"), HexColor("#F4F6F9"), HexColor("#D0D5DD")
    styles = {
        "h": ParagraphStyle("h", fontName="PlexSerif-Bold", fontSize=18, leading=22, textColor=NAVY_DARK,
                            spaceBefore=0, spaceAfter=8),
        "sub": ParagraphStyle("sub", fontName="Inter", fontSize=9.5, leading=13, textColor=INK,
                              spaceBefore=0, spaceAfter=6),
        "note": ParagraphStyle("note", fontName="Inter", fontSize=8, leading=11, textColor=MUTED,
                               spaceBefore=0, spaceAfter=0),
        "stat": ParagraphStyle("stat", fontName="Inter", fontSize=8.2, leading=11.5, textColor=INK, spaceAfter=2),
        "statb": ParagraphStyle("statb", fontName="Inter-Bold", fontSize=8.2, leading=11.5, textColor=NAVY, spaceAfter=0),
        "td": ParagraphStyle("td", fontName="Inter", fontSize=7.8, leading=10.4, textColor=INK),
        "th": ParagraphStyle("th", fontName="Inter-Bold", fontSize=7.4, leading=9.5, textColor=white),
        "cellb": ParagraphStyle("cellb", fontName="Inter-Bold", fontSize=8, leading=10.6, textColor=INK),
        "co": ParagraphStyle("co", fontName="Inter", fontSize=7.4, leading=10, textColor=MUTED),
    }
    def P(text, st="td"):
        return Paragraph(str(text), styles[st])

    story = [
        P(f"Daily Shortlist — {nice}", "h"),
        P(f"Top {summary['n']} roles passing your filters · {summary['new_short']}", "sub"),
        P("Local only, never emailed. The assistant never applies for you.", "note"),
        Spacer(1, 12),
    ]

    s = summary
    left = [
        P("In the index", "statb"),
        P(f"{s['scanned']} jobs scanned · {s['passing']} passing filters", "stat"),
        P(s["new_detail"], "stat"),
        P(f"Track A {s['track_a']} · Track B {s['track_b']} · both A+B {s['track_ab']}", "stat"),
        P(f"Watchlist hits: {s['watch_passing']} of {s['passing']} passing", "stat"),
    ]
    right = [
        P(f"This shortlist ({s['n']})", "statb"),
        P(f"Pay: {s['pay_range']}", "stat"),
        P(f"Listed pay {s['listed']} · estimated {s['estimated']}"
          + (f" · no figure {s['unlisted']}" if s["unlisted"] else ""), "stat"),
        P(f"Watchlist hits in this shortlist: {s['watch_top']} of {s['n']}", "stat"),
        P(f"Top skill gaps (high-fit jobs): {s['gaps_line']}", "stat"),
    ]
    grid = Table([[left, right]], colWidths=[3.55*inch, 3.55*inch])
    grid.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (0, 0), 8), ("RIGHTPADDING", (0, 0), (0, 0), 8),
        ("LEFTPADDING", (1, 0), (1, 0), 10), ("RIGHTPADDING", (1, 0), (1, 0), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, -1), BOX),
        ("LINEBEFORE", (0, 0), (0, 0), 2.5, GOLD),
        ("LINEBETWEEN", (0, 0), (1, 0), 0.4, RULE),
    ]))
    story.append(grid)
    story.append(Spacer(1, 6))
    story.append(P(s["fit_line"], "note"))
    story.append(Spacer(1, 14))

    data = [[P("Fit", "th"), P("Role", "th"), P("Pay", "th"), P("Track", "th"), P("Status", "th")]]
    for r in rows:
        if r.get("pay_max") is not None:
            pay = f"${float(r['pay_max']):.0f}/hr" if r["pay_unit"] == "hour" else f"${float(r['pay_max'])/1000:.0f}k"
        elif r.get("pay_estimate"):
            pay = f"~${float(r['pay_estimate'])/1000:.0f}k (estimate)"
        else:
            pay = "pay n/a"
        role = [P(_esc(r["title"]), "cellb"), P(_esc(r["company"] or ""), "co")]
        data.append([P(f"{float(r['fit_score']):.0f}"), role, P(pay), P(r["track"] or ""), P(r["status"])])
    usable = 7.3 * inch
    t = Table(data, colWidths=[0.45*inch, 4.35*inch, 1.25*inch, 0.55*inch, 0.7*inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, 0), 5), ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        ("TOPPADDING", (0, 1), (-1, -1), 5), ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("LINEABOVE", (0, 0), (-1, 0), 2, GOLD),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, HexColor("#F7F8FB")]),
    ]))
    story.append(t)

    def frame(c, d):
        c.saveState()
        c.setFillColor(NAVY_DARK); c.rect(0, letter[1] - 0.40*inch, letter[0], 0.40*inch, fill=1, stroke=0)
        c.setFillColor(GOLD); c.rect(0, letter[1] - 0.43*inch, letter[0], 0.03*inch, fill=1, stroke=0)
        c.setFillColor(white); c.setFont("Inter", 7.5)
        c.drawString(0.6*inch, letter[1] - 0.25*inch, "CHRISTINA HENKE REA  ·  DAILY JOB DIGEST  ·  LOCAL ONLY, NEVER EMAILED")
        c.setFillColor(NAVY_DARK); c.rect(0, 0, letter[0], 0.28*inch, fill=1, stroke=0)
        c.setFillColor(white); c.setFont("Inter", 6.8)
        c.drawString(0.6*inch, 0.11*inch, "Open a posting yourself if you want to apply. Nothing in this assistant submits or emails an application.")
        c.restoreState()

    doc = SimpleDocTemplate(str(out_path), pagesize=letter, leftMargin=0.6*inch, rightMargin=0.6*inch,
                            topMargin=0.62*inch, bottomMargin=0.42*inch,
                            title=f"Daily Shortlist — {nice}", author=owner()["name"])
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return {"path": str(out_path), "n": len(rows), "scope": summary["new_short"], "day": day,
            "emailed": False, "summary": {k: summary[k] for k in ("scanned", "passing", "listed", "estimated", "watch_top", "top_gaps", "new_short")}}

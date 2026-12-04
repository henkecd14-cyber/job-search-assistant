"""Evidence timeline: dated events from the resume and from verifiable local project files.

Everything here is derived, nothing is typed in by hand:
  * resume.txt   -> one event per bullet under each dated role (date = role start month), plus dated education.
                    Year-only entries (e.g. "2004 - 2005") are skipped: no invented months.
  * builds.txt   -> one event per build line; date = earliest source-file mtime of that project folder (if it exists).
  * local files  -> eval runs (state/evals mtimes), call tracing (tracing.py + state/traces), LLM call log (llm_calls),
                    first ingest (jobs.first_seen), claims audit module (claims.py + unit-test count).
Skill names come from skills.TAXONOMY. Skill groups are generated from the taxonomy group with the overrides in
GROUP_OVERRIDES. Strength = a plain count of events that mention a skill (method text is shipped with the API).

Pure functions (parse_resume, filter_events, group_by_month, timeline_csv, ...) are unit-tested; build_events does the I/O.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import datetime
from pathlib import Path

from .skills import TAXONOMY, _COMPILED, extract_skills

GROUPS = ["Backend", "AI", "Cloud", "Observability", "Data", "Other"]
_BASE = {"ai": "AI", "eng": "Backend", "cloud": "Cloud", "fin": "Other"}
GROUP_OVERRIDES = {
    "LangSmith / observability": "Observability",
    "Vector DBs": "Data",
    "ETL / data pipelines": "Data",
    "SQL / Postgres": "Data",
    "Data platforms (Spark/Snowflake/Databricks)": "Data",
    "Knowledge graphs / Neo4j": "Data",
    "Portfolio / fund accounting": "Data",
}
MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}
MONTH_NAMES = {v: k for k, v in MONTHS.items()}
STRENGTH_METHOD = ("Evidence count = number of timeline events (resume bullets, builds, local project files) whose text matches "
                   "the skill's taxonomy pattern. It is a count, not a confidence score.")


def skill_group(skill: str) -> str:
    if skill in GROUP_OVERRIDES:
        return GROUP_OVERRIDES[skill]
    base = TAXONOMY.get(skill, (None, "other"))[1]
    return _BASE.get(base, "Other")


def skills_in(text: str) -> list[str]:
    """Taxonomy skills mentioned in text, ordered by first position in the text."""
    found = extract_skills(text or "")
    pos = {s: (_COMPILED[s].search(text).start() if _COMPILED[s].search(text) else 10**6) for s in found}
    return sorted(found, key=lambda s: pos[s])


def _event(eid, ts, text, source, kind, precision="month", skills=None, context=None):
    skills = skills_in(text) if skills is None else list(skills)
    groups = list(dict.fromkeys(skill_group(s) for s in skills)) or ["Other"]
    return {"id": eid, "ts": ts, "month": ts[:7], "precision": precision, "skill": skills[0] if skills else "",
            "skills": skills, "group": groups[0], "groups": groups, "text": text, "source": source, "kind": kind,
            "context": context}


# ---------------------------------------------------------------- resume
_ROLE = re.compile(r"^(?P<org>\S.*?)\s{2,}(?P<s>[A-Z][a-z]+ \d{4})\s*[\u2013\-]\s*(?P<e>[A-Z][a-z]+ \d{4}|Present)\s*$")
_EDU = re.compile(r"^(?P<what>.*?)\s*\u00b7\s*(?P<d>[A-Z][a-z]+ \d{4})\s*$")
_YEAR_ONLY = re.compile(r"\s(?:19|20)\d{2}\s*[\u2013\-]\s*(?:19|20)\d{2}\s*$")


def _ym(label: str):
    m = re.match(r"([A-Z][a-z]+) (\d{4})$", label.strip())
    if not m or m.group(1) not in MONTHS:
        return None
    return f"{m.group(2)}-{MONTHS[m.group(1)]:02d}"


def _clean(s: str) -> str:
    s = re.sub(r"-\s*\n\s*", "-", s)          # "GPT-\n4o" -> "GPT-4o"
    return re.sub(r"\s+", " ", s).strip()


def parse_resume(text: str):
    """Return (events, skipped). skipped = year-only dated lines that were left out on purpose."""
    lines = (text or "").splitlines()
    events, skipped = [], []
    org = role = period = None
    start = None
    i = 0
    bullet, bullet_line = [], 0

    def flush():
        nonlocal bullet, bullet_line
        if bullet and start:
            body = _clean("\n".join(bullet))
            n = len([e for e in events if e["context"] == org]) + 1
            events.append(_event(f"resume:{start}:{org}:{n}", f"{start}-01T00:00:00", body,
                                 f"resume.txt line {bullet_line} ({org}, {period})", "resume",
                                 context=org))
        bullet, bullet_line = [], 0

    while i < len(lines):
        raw = lines[i]
        s = raw.rstrip()
        m = _ROLE.match(s.strip()) if s and not s.lstrip().startswith("\u2022") else None
        if m and _ym(m.group("s")):
            flush()
            org = m.group("org").strip()
            start = _ym(m.group("s"))
            period = f"{m.group('s')} \u2013 {m.group('e')}"
            i += 2 if i + 1 < len(lines) else 1   # skip the title/location line
            continue
        if _YEAR_ONLY.search(s):
            skipped.append(_clean(s)[:90])
        e = _EDU.match(s.strip())
        if e and _ym(e.group("d")) and re.search(r"Bachelor|Master|Science|Degree", e.group("what")):
            flush()
            start_e = _ym(e.group("d"))
            events.append(_event(f"resume:{start_e}:education", f"{start_e}-01T00:00:00", _clean(e.group("what")),
                                 f"resume.txt line {i + 1} (Education)", "resume", context="Education"))
            org = None
            start = None
            i += 1
            continue
        if s.lstrip().startswith("\u2022") and start:
            flush()
            bullet = [s.lstrip().lstrip("\u2022").strip()]
            bullet_line = i + 1
        elif bullet and s.strip() and raw.startswith(" "):
            bullet.append(s.strip())
        elif not s.strip() or re.match(r"^[A-Z][A-Z &]+$", s.strip()):
            flush()
            if re.match(r"^[A-Z][A-Z &]+$", s.strip()):
                org = start = None
        i += 1
    flush()
    return events, skipped


# ---------------------------------------------------------------- builds
def parse_builds(text: str, project_dates: dict[str, tuple[str, str]]):
    """project_dates: name -> (iso ts, source note). Lines look like 'RAG prototype (2026, ...): ...' or 'RAG prototype: ...'."""
    events, undated = [], []
    for n, raw in enumerate((text or "").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        name = re.split(r"\s*(?:\(|:)", line, maxsplit=1)[0].strip()
        body = line.split(":", 1)[1].strip() if ":" in line else line
        if name not in project_dates:
            undated.append(name)
            continue
        ts, note = project_dates[name]
        events.append(_event(f"builds:{n}", ts, f"{name}: {body}", f"builds.txt line {n}; date = {note}", "builds",
                             precision="day", context=name))
    return events, sorted(set(undated))


# ---------------------------------------------------------------- filtering / grouping
def _month_ok(m: str | None) -> bool:
    return bool(m) and bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m))


def filter_events(events, q: str = "", start: str | None = None, end: str | None = None, groups=None):
    """Free-text (all words must match text/skills/groups/source), inclusive month range, any-of groups."""
    words = [w for w in (q or "").lower().split() if w]
    gs = {g for g in (groups or []) if g}
    out = []
    for e in events:
        if _month_ok(start) and e["month"] < start:
            continue
        if _month_ok(end) and e["month"] > end:
            continue
        if gs and not gs.intersection(e["groups"]):
            continue
        hay = " ".join([e["text"], " ".join(e["skills"]), " ".join(e["groups"]), e["source"], e.get("context") or ""]).lower()
        if any(w not in hay for w in words):
            continue
        out.append(e)
    return out


def sort_events(events):
    """Newest first; same timestamp keeps source order (stable)."""
    return sorted(events, key=lambda e: e["ts"], reverse=True)


def month_label(m: str) -> str:
    y, mo = m.split("-")
    return f"{MONTH_NAMES[int(mo)]} {y}"


def group_by_month(events):
    """[{month, label, events}] newest month first."""
    out: dict[str, list] = {}
    for e in sort_events(events):
        out.setdefault(e["month"], []).append(e)
    return [{"month": m, "label": month_label(m), "events": evs} for m, evs in sorted(out.items(), reverse=True)]


def group_counts(events):
    c = {g: 0 for g in GROUPS}
    for e in events:
        for g in e["groups"]:
            c[g] = c.get(g, 0) + 1
    return c


def annotate_job(events, job_skills):
    """Mark events whose skills intersect the job's required skills. Returns (events, evidence rows, coverage)."""
    req = list(dict.fromkeys(s["skill"] for s in job_skills))
    status = {s["skill"]: s["status"] for s in job_skills}
    out = []
    for e in events:
        hit = [s for s in e["skills"] if s in status]
        out.append({**e, "job_match": hit})
    return out, req, status


def evidence_rows(all_events, job_skills):
    rows = []
    for s in job_skills:
        n = sum(1 for e in all_events if s["skill"] in e["skills"])
        rows.append({"skill": s["skill"], "status": s["status"], "count": n, "group": skill_group(s["skill"])})
    rows.sort(key=lambda r: (-r["count"], r["skill"]))
    covered = sum(1 for r in rows if r["count"] > 0)
    return {"rows": rows, "covered": covered, "required": len(rows), "method": STRENGTH_METHOD}


# ---------------------------------------------------------------- CSV
CSV_HEADER = ["Date", "Skill", "Skill group", "Event", "Source"]


def csv_cell(value) -> str:
    """Excel-safe text: neutralize formula starters, then RFC 4180 quoting for commas, quotes, CR and LF."""
    s = "" if value is None else str(value)
    if s and s[0] in "=+@\t\r" or (s.startswith("-") and not re.match(r"-\d", s)):
        s = "'" + s
    if any(c in s for c in ',"\r\n'):
        s = '"' + s.replace('"', '""') + '"'
    return s


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "company"


def csv_filename(company: str, day: str) -> str:
    return f"{slugify(company)}-timeline-{day}.csv"


def timeline_csv(events, role: str, company: str, fit_score, export_date: str) -> str:
    """UTF-8 text with a leading BOM (Excel), CRLF rows, 4 metadata rows, a blank row, then the table."""
    fit = "" if fit_score is None else f"{float(fit_score):g}"
    rows = [["Role", role], ["Company", company], ["Fit score", fit], ["Export date", export_date], [], CSV_HEADER]
    for e in sort_events(events):
        rows.append([e["month"], "; ".join(e["skills"]), "; ".join(e["groups"]), e["text"], e["source"]])
    body = "\r\n".join(",".join(csv_cell(c) for c in r) for r in rows) + "\r\n"
    return "\ufeff" + body


# ---------------------------------------------------------------- I/O: build the real events
def _iso_from_mtime(p: Path) -> str:
    return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%dT%H:%M:%S")


def _earliest_source_mtime(folder: Path):
    skip = {"node_modules", ".venv", ".next", ".git", "__pycache__", "state", "dist", "build"}
    best = None
    if not folder.exists():
        return None
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            if f.endswith((".py", ".ts", ".tsx", ".md")):
                t = os.path.getmtime(os.path.join(root, f))
                best = t if best is None or t < best else best
    return datetime.fromtimestamp(best).strftime("%Y-%m-%dT%H:%M:%S") if best else None


def build_dirs(cfg) -> dict[str, str]:
    """Project name -> folder, from BUILD_DIRS in .env ("Name=/path;Name=/path"). Empty when unset."""
    out = {}
    for part in (getattr(cfg, "build_dirs", "") or "").split(";"):
        name, sep, path = part.partition("=")
        if sep and name.strip() and path.strip():
            out[name.strip()] = path.strip()
    return out


def local_events(cfg, conn, root: Path):
    ev = []
    # eval runs, one event per month
    evdir = Path(cfg.state_dir) / "evals"
    runs = sorted(evdir.glob("eval_*.json")) if evdir.exists() else []
    by_month: dict[str, list[Path]] = {}
    for p in runs:
        by_month.setdefault(_iso_from_mtime(p)[:7], []).append(p)
    for m, ps in sorted(by_month.items()):
        last = ps[-1]
        nd = None
        try:
            nd = json.loads(last.read_text()).get("ranking", {}).get("ndcg@10")
        except Exception:
            pass
        txt = (f"{len(ps)} automated eval run(s) this month (first {_iso_from_mtime(ps[0])[:16].replace('T', ' ')}, "
               f"latest {_iso_from_mtime(last)[:16].replace('T', ' ')})" + (f"; latest ranking NDCG@10 {nd}" if nd is not None else ""))
        ev.append(_event(f"local:evals:{m}", _iso_from_mtime(ps[0]), txt,
                         f"state/evals/{ps[0].name} \u2026 {last.name} (file mtimes)", "local", precision="day", skills=["Evals"],
                         context="Evals"))
    # tracing
    tp = root / "jobassist" / "tracing.py"
    tdir = Path(cfg.state_dir) / "traces"
    lines = sum(len(p.read_text().splitlines()) for p in tdir.glob("*.jsonl")) if tdir.exists() else 0
    if tp.exists():
        key = "set" if os.environ.get("LANGSMITH_API_KEY") else "not set"
        ev.append(_event("local:tracing", _iso_from_mtime(tp),
                         f"Call tracing instrumented (local JSONL, {lines} trace lines in state/traces); LangSmith API key {key}.",
                         "jobassist/tracing.py (mtime), state/traces/*.jsonl", "local", precision="day",
                         skills=["LangSmith / observability"], context="Observability"))
    # LLM call log
    try:
        r = conn.execute("SELECT min(ts) t0, count(*) n FROM llm_calls").fetchone()
        if r and r["n"]:
            ev.append(_event("local:llm_calls", r["t0"].strftime("%Y-%m-%dT%H:%M:%S"),
                             f"LLM call logging to Postgres: {r['n']} calls recorded (provider, tokens, latency, errors).",
                             "database table llm_calls (first ts)", "local", precision="day",
                             skills=["LangSmith / observability", "LLMs / GenAI"], context="Observability"))
    except Exception:
        pass
    # first ingest
    try:
        r = conn.execute("SELECT min(first_seen) t0, count(*) n FROM jobs").fetchone()
        if r and r["n"]:
            ev.append(_event("local:ingest", r["t0"].strftime("%Y-%m-%dT%H:%M:%S"),
                             f"First job scan stored in Postgres: {r['n']} listings ingested and scored.",
                             "database table jobs (min first_seen)", "local", precision="day",
                             skills=["ETL / data pipelines", "SQL / Postgres"], context="Pipeline"))
    except Exception:
        pass
    # claims audit
    cp, tp2 = root / "jobassist" / "claims.py", root / "tests" / "test_claims.py"
    if cp.exists():
        n_tests = len(re.findall(r"^def test_", tp2.read_text(), re.M)) if tp2.exists() else 0
        n_rules = len(re.findall(r"^def rule_", cp.read_text(), re.M))
        ev.append(_event("local:claims", _iso_from_mtime(cp),
                         f"Deterministic claims audit for outreach drafts: {n_rules} rules, {n_tests} unit tests.",
                         "jobassist/claims.py, tests/test_claims.py (mtime)", "local", precision="day",
                         skills=["Guardrails", "Python"], context="Guardrails"))
    return ev


def build_events(cfg, conn, root: Path | None = None):
    """All real events + notes about anything skipped. Reads files and the database; no network."""
    root = root or Path(__file__).resolve().parent.parent
    prof = Path(cfg.profile_dir)
    events, skipped = [], []
    rp = prof / "resume.txt"
    if rp.exists():
        e, sk = parse_resume(rp.read_text())
        events += e
        skipped += [f"resume (year only, no month): {s}" for s in sk]
    bp = prof / "builds.txt"
    if bp.exists():
        dirs = {**build_dirs(cfg), "Job search assistant": str(root)}
        pd = {}
        for name, d in dirs.items():
            ts = _earliest_source_mtime(Path(d))
            if ts:
                pd[name] = (ts, f"earliest source-file mtime in {d}")
        e, undated = parse_builds(bp.read_text(), pd)
        events += e
        skipped += [f"builds.txt project without a verifiable folder: {u}" for u in undated]
    events += local_events(cfg, conn, root)
    return events, skipped

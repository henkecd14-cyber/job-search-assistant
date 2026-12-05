"""Unit tests: CSV escaping, timeline grouping/filtering, resume parsing, friction warnings. Run: .venv/bin/python -m pytest tests -q"""
import csv
import io
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobassist import timeline as tl
from jobassist.friction import build_warnings

RESUME = """\
PROFESSIONAL EXPERIENCE

CREA Consulting Inc.                                                                             June 2025 \u2013 Present
AI Engineer & Agentic Automation Developer                                                       Troy, NY (Remote)
\u2022   Architected agentic pipelines (Python, Claude, GPT-
    4o, MCP) for operational workflow automation.
\u2022   Built Vision-LLM OCR pipelines, saving "hours", per week.

Themis Technology                                                                             May 2017 \u2013 March 2019
Technical Business Analyst                                                          New York, NY
\u2022   Engineered migrations across Advent Geneva, APX, Addepar with SQL.

EARLY CAREER HISTORY
Brown Brothers Harriman | Associate \u2014 New York, NY                                 2004 \u2013 2005

EDUCATION
Northeastern University (Cum Laude)                                                                     Boston, MA
Bachelor of Science, Business Finance \u00b7 September 2004
"""


def ev():
    events, skipped = tl.parse_resume(RESUME)
    return events, skipped


# ---- parsing
def test_parse_resume_dates_and_skips():
    events, skipped = ev()
    assert [e["month"] for e in events] == ["2025-06", "2025-06", "2017-05", "2004-09"]
    assert len(skipped) == 1 and "Brown Brothers" in skipped[0]          # year-only entry is skipped, not invented
    assert events[0]["text"].startswith("Architected agentic pipelines (Python, Claude, GPT-4o, MCP)")  # hyphen join
    assert "resume.txt line" in events[0]["source"] and "CREA Consulting Inc." in events[0]["source"]


def test_skills_and_groups_generated():
    events, _ = ev()
    first = events[0]
    assert "Python" in first["skills"] and "Backend" in first["groups"] and "AI" in first["groups"]
    assert tl.skill_group("AWS") == "Cloud"
    assert tl.skill_group("LangSmith / observability") == "Observability"
    assert tl.skill_group("SQL / Postgres") == "Data"
    assert tl.skill_group("Addepar") == "Other"
    assert events[-1]["skills"] == [] and events[-1]["groups"] == ["Other"]


def test_parse_builds_dates_from_project_folders():
    txt = "RAG prototype (2026, local prototype): Python RAG with pgvector.\nRAG prototype: FastAPI backend.\nUnknown tool: nothing.\n"
    events, undated = tl.parse_builds(txt, {"RAG prototype": ("2026-12-02T01:57:00", "earliest source-file mtime in /x")})
    assert len(events) == 2 and events[0]["month"] == "2026-12" and undated == ["Unknown tool"]
    assert "builds.txt line 1" in events[0]["source"]


def test_build_dirs_come_from_setting():
    from types import SimpleNamespace
    cfg = SimpleNamespace(build_dirs="RAG prototype=/x/rag; AIS assistant=/y ;broken entry")
    assert tl.build_dirs(cfg) == {"RAG prototype": "/x/rag", "AIS assistant": "/y"}
    assert tl.build_dirs(SimpleNamespace(build_dirs="")) == {}


# ---- filtering
def test_filter_text_range_groups():
    events, _ = ev()
    assert len(tl.filter_events(events)) == 4
    assert [e["month"] for e in tl.filter_events(events, q="ocr")] == ["2025-06"]
    assert len(tl.filter_events(events, q="python claude")) == 1             # all words must match
    assert tl.filter_events(events, q="zzz") == []
    assert [e["month"] for e in tl.filter_events(events, start="2017-01", end="2025-12")] == ["2025-06", "2025-06", "2017-05"]
    assert [e["month"] for e in tl.filter_events(events, end="2010-01")] == ["2004-09"]
    assert len(tl.filter_events(events, groups=["Cloud"])) == 0
    assert len(tl.filter_events(events, groups=["AI"])) >= 1
    assert len(tl.filter_events(events, start="not-a-month")) == 4          # bad month is ignored


def test_group_by_month_newest_first():
    events, _ = ev()
    months = tl.group_by_month(events)
    assert [m["month"] for m in months] == ["2025-06", "2017-05", "2004-09"]
    assert months[0]["label"] == "June 2025" and len(months[0]["events"]) == 2
    assert tl.group_counts(events)["Other"] >= 1


def test_group_order_within_month_newest_ts_first():
    a = {**ev()[0][0], "id": "a", "ts": "2026-12-01T09:00:00", "month": "2026-12"}
    b = {**ev()[0][0], "id": "b", "ts": "2026-12-02T09:00:00", "month": "2026-12"}
    assert [e["id"] for e in tl.group_by_month([a, b])[0]["events"]] == ["b", "a"]


def test_evidence_rows_are_counts():
    events, _ = ev()
    r = tl.evidence_rows(events, [{"skill": "Python", "status": "HAVE"}, {"skill": "AWS", "status": "GAP"}])
    by = {x["skill"]: x["count"] for x in r["rows"]}
    assert by == {"Python": 1, "AWS": 0} and r["covered"] == 1 and r["required"] == 2
    assert "not a confidence score" in r["method"]


# ---- CSV
def test_csv_cell_escaping():
    assert tl.csv_cell("plain") == "plain"
    assert tl.csv_cell("a,b") == '"a,b"'
    assert tl.csv_cell('say "hi"') == '"say ""hi"""'
    assert tl.csv_cell("line1\nline2") == '"line1\nline2"'
    assert tl.csv_cell(None) == ""
    assert tl.csv_cell("=SUM(A1)") == "'=SUM(A1)"          # formula injection guard
    assert tl.csv_cell("-5") == "-5"


def test_timeline_csv_bom_metadata_roundtrip():
    events, _ = ev()
    out = tl.timeline_csv(events, "Sr. Engineer, AI", 'Acme "Co"', 85.5, "2026-12-02")
    assert out.startswith("\ufeff")
    assert out.encode("utf-8")[:3] == b"\xef\xbb\xbf"
    rows = list(csv.reader(io.StringIO(out.lstrip("\ufeff"))))
    assert rows[0] == ["Role", "Sr. Engineer, AI"] and rows[1] == ["Company", 'Acme "Co"']
    assert rows[2] == ["Fit score", "85.5"] and rows[3] == ["Export date", "2026-12-02"]
    assert rows[4] == [] and rows[5] == tl.CSV_HEADER == ["Date", "Skill", "Skill group", "Event", "Source"]
    assert len(rows) == 6 + 4 and rows[6][0] == "2025-06"
    assert any('saving "hours", per week' in r[3] for r in rows[6:])         # quotes and commas survive the round trip
    assert "\r\n" in out


def test_csv_filename():
    assert tl.csv_filename("Addepar", "2026-12-02") == "addepar-timeline-2026-12-02.csv"
    assert tl.csv_filename("Select Minds, Inc.", "2026-12-02") == "select-minds-inc-timeline-2026-12-02.csv"
    assert tl.csv_filename("", "2026-12-02") == "company-timeline-2026-12-02.csv"


# ---- friction warnings
def test_warnings_from_real_fields_only():
    job = {"fit": {"gaps": [{"skill": "AWS"}, {"skill": "Java / C# / Go"}], "penalties": [{"why": "clearance required", "points": 25}],
                   "components": {"semantic": 0.4}}, "pay_max": None, "filter_flags": [{"ok": None, "msg": "location unclear"}],
           "posted_at": "2026-10-01T00:00:00+00:00"}
    w = build_warnings(job, {"AWS": 15, "Java / C# / Go": 8}, 41, True, datetime(2026, 12, 2, tzinfo=timezone.utc))
    by = {x["id"]: x["severity"] for x in w}
    assert by["gap:AWS"] == "high" and by["gap:Java / C# / Go"] == "medium"
    assert by["penalty:clearance required"] == "high" and by["staffing"] == "medium"
    assert by["pay-unlisted"] == "low" and by["stale"] == "low" and by["semantic-low"] == "medium"
    assert by["flag:location unclear"] == "medium"
    assert [x["severity"] for x in w] == sorted((x["severity"] for x in w), key=["high", "medium", "low"].index)


def test_warnings_empty_when_clean():
    job = {"fit": {"gaps": [], "penalties": [], "components": {"semantic": 0.8}}, "pay_max": 200000, "filter_flags": [{"ok": True, "msg": "ok"}]}
    assert build_warnings(job, {}, 41, False, None) == []

"""Friction warnings for one job, derived only from stored data (scorer output, company profile, posting fields).

Severity (stated in the UI):
  high    a scorer penalty for a hard blocker (clearance, PhD), a gap in a core-weighted tool (score.CORE),
          or a gap that is missing in 10+ of the high-fit roles (a market-wide blocker)
  medium  other missing tools, junior-level penalty, staffing agency, unclear filter flags, weak resume similarity (< 50%)
  low     pay not listed, listing only (no full JD), posting older than 30 days
No confidence numbers are produced. Empty list = nothing to warn about.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .score import CORE

ORDER = {"high": 0, "medium": 1, "low": 2}
METHOD = ("High: hard-blocker penalty, a gap in a core-weighted tool, or a gap missing in 10+ high-fit roles. "
          "Medium: other gaps, staffing agency, unclear filter flags, resume similarity under 50%. "
          "Low: pay not listed, listing-only JD, posting older than 30 days.")
HIGH_PENALTIES = ("clearance", "phd")


def build_warnings(job: dict, gap_counts: dict | None = None, high_fit_n: int | None = None,
                   is_staffing: bool | None = None, now: datetime | None = None) -> list[dict]:
    fit = job.get("fit") or {}
    gap_counts = gap_counts or {}
    out: list[dict] = []

    def add(wid, sev, title, detail, source):
        out.append({"id": wid, "severity": sev, "title": title, "detail": detail, "source": source})

    for g in fit.get("gaps") or []:
        skill = g.get("skill") if isinstance(g, dict) else g
        n = gap_counts.get(skill)
        core = skill in CORE
        wide = n is not None and n >= 10
        sev = "high" if core or wide else "medium"
        bits = [f"The posting asks for {skill}, which is not on your resume or builds."]
        if n is not None and high_fit_n:
            bits.append(f"It is missing in {n} of {high_fit_n} high-fit roles.")
        if core:
            bits.append("Core-weighted tool (counts 1.5x in the tool-match score).")
        add(f"gap:{skill}", sev, f"Missing skill: {skill}", " ".join(bits), "fit.gaps, gap report")

    for p in fit.get("penalties") or []:
        why = str(p.get("why", ""))
        low = why.lower()
        if any(k in low for k in HIGH_PENALTIES):
            sev = "high"
        elif "listing only" in low:
            sev = "low"
        else:
            sev = "medium"
        add(f"penalty:{why}", sev, f"Score penalty: {why}", f"The scorer subtracted {p.get('points')} points.", "fit.penalties")

    if is_staffing:
        add("staffing", "medium", "Staffing agency", "Ask who the end client is and the approved pay or bill rate before a screen.", "company profile")

    if job.get("pay_max") is None:
        add("pay-unlisted", "low", "Pay not listed", "The posting does not state pay. Ask the recruiter for the range.", "posting")

    for f in job.get("filter_flags") or []:
        if f.get("ok") is not True:
            add(f"flag:{f.get('msg')}", "high" if f.get("ok") is False else "medium", f"Filter check: {f.get('msg')}",
                "This posting did not clearly meet one of your saved filters.", "filter flags")

    sem = (fit.get("components") or {}).get("semantic")
    if sem is not None and float(sem) < 0.5:
        add("semantic-low", "medium", "Weak resume similarity", f"Resume similarity is {float(sem) * 100:.0f}% of the scale for this posting.", "fit.components")

    posted = job.get("posted_at")
    if posted:
        try:
            dt = posted if isinstance(posted, datetime) else datetime.fromisoformat(str(posted).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            days = ((now or datetime.now(timezone.utc)) - dt).days
            if days > 30:
                add("stale", "low", "Older posting", f"Posted {days} days ago; it may already be filled.", "posting date")
        except Exception:
            pass

    out.sort(key=lambda w: (ORDER[w["severity"]], w["title"]))
    return out

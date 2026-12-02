"""Skill and title-family descriptions for the dashboard glossary.

Descriptions live in jobassist/data/glossary.json so new ones can be added
without code changes. Unknown skills and title families get an honest fallback
instead of invented copy. Typical pay is attached only from listed salaries
already in the database (never guessed).
"""
from __future__ import annotations

import json, re, statistics
from collections import Counter, defaultdict
from pathlib import Path

from .skills import TAXONOMY

DATA_PATH = Path(__file__).resolve().parent / "data" / "glossary.json"
PAY_MIN_N = 3  # do not show a "typical" range with fewer listed salaries

# More specific patterns first. Seniority and locations are ignored for the family name.
_PATTERNS = [
    (r"^(multiple roles|several roles)$", "Multiple roles"),
    (r"\b(intern|internship|apprenticeship|apprentice|addegrad|new grad|early career|stagiaire|stage de|graduate)\b", "Intern / Early Career"),
    (r"forward[\s\-]*deploy|forward deployment|\bfde\b", "Forward Deployed Engineer"),
    (r"\b(sdet|qa automation|test automation|ai[- ]assisted test|quality assurance|\bqa\b|\bsdet\b|test engineer)\b", "Test / QA Engineer"),
    (r"\b(app ?sec|security engineer|ai security|devsecops|cybersecurity)\b", "AI Security Engineer"),
    (r"solutions? architect|solution architect", "Solutions Architect"),
    (r"\bai architect\b|architecte(?:s)?(?:\s+technologies)?\s+ia|head of ai architecture", "AI Architect"),
    (r"\b(product manager|product management|project manager)\b", "Product Manager"),
    (r"\b(engineering manager|head of engineering|\bcto\b|technical co-founder)\b", "Engineering Leadership"),
    (r"\bagentic\b", "Agentic AI Engineer"),
    (r"\b(data analyst|business intelligence)\b", "Data Analyst"),
    (r"\b(llm|large language model)\b", "LLM Engineer"),
    (r"applied ai", "Applied AI Engineer"),
    (r"automation engineer|ai automation|ai\s*[&+/]\s*automation|intelligent automation", "AI Automation Engineer"),
    (r"machine learning|\bml engineer\b|\bai/?ml\b", "Machine Learning Engineer"),
    (r"application engineer|product engineer|ai builder", "AI Application Engineer"),
    (r"\b(ai engineer|gen(?:ai|erative ai) engineer|frontier ai|ai software engineer|ai engineering)\b", "AI Engineer"),
    (r"\b(data engineer|data engineering)\b", "Data Engineer"),
    (r"data scientist", "Data Scientist"),
    (r"applied scientist", "Applied Scientist"),
    (r"\b(sre|site reliability)\b", "Site Reliability Engineer"),
    (r"platform engineer|ai platforms", "Platform Engineer"),
    (r"\bdevops\b", "DevOps Engineer"),
    (r"geneva|\bapx\b|\baxys\b|portfolio accounting|fund accounting|portfolio accountant|investment performance", "Geneva / Portfolio Consultant"),
    (r"solutions? consultant|implementation consultant|delivery consultant|financial data", "Solutions Consultant"),
    (r"account executive|sales engineer|\bsales\b|business development", "Sales / Account Executive"),
    (r"business analyst|requirements engineer", "Business Analyst"),
    (r"customer success|client services|application administrator", "Client / Customer Success"),
    (r"\bactuarial\b", "Actuarial"),
    (r"full[- ]stack|fullstack|ai developer|python (?:developer|engineer)|software developer|principal developer|senior developer|backend engineer|founding engineer|nlp|large language models developer", "Full Stack / AI Developer"),
    (r"software engineer|software development engineer|\bsde\b|\bswe\b|technical lead \(ai", "Software Engineer"),
    (r"\b(accountant|financial analyst|financial accounting|loan accounting|fund administration)\b", "Finance / Accounting"),
]

_LOCATIONISH = re.compile(
    r"^(?:[\w .'-]+,\s*)?(?:al|ak|az|ar|ca|co|ct|dc|de|fl|ga|hi|ia|id|il|in|ks|ky|la|ma|md|me|mi|mn|mo|ms|mt|nc|nd|ne|nh|nj|nm|nv|ny|oh|ok|or|pa|ri|sc|sd|tn|tx|ut|va|vt|wa|wi|wv|nyc|sf|la|uk|usa|us|canada|europe|remote|hybrid|amsterdam|london|zurich|beijing|pune|cardiff|bristol|manchester|sheffield|leeds|toronto|germany|switzerland|netherlands)(?:\b.*)?$",
    re.I,
)
_ROLE_WORD = re.compile(r"engineer|manager|analyst|consultant|developer|architect|director|officer|nurse|accountant|designer|scientist|intern|sales|associate|specialist", re.I)


def _load():
    raw = json.loads(DATA_PATH.read_text()) if DATA_PATH.exists() else {"skills": {}, "titles": {}}
    return raw.get("skills") or {}, raw.get("titles") or {}


def skill_fallback(name):
    return {
        "id": name,
        "name": name,
        "blurb": f"{name} is a tool or practice mentioned in postings on this list.",
        "why": "It showed up in a job you are reviewing. Check the JD snippet to see how they use it — there is no pre-written note for this name yet.",
        "fallback": True,
        "status": TAXONOMY[name][0] if name in TAXONOMY else "UNKNOWN",
        "group": TAXONOMY[name][1] if name in TAXONOMY else "other",
    }


def title_fallback(family):
    return {
        "family": family,
        "day_to_day": (
            f"A {family} role, as titled in the posting. Open the job for the actual day-to-day work — "
            "there is no pre-written description for this title family yet."
        ),
        "maps": (
            "Compare the fit breakdown (tools, resume lines, and title/track score) with this posting. "
            "A written mapping will appear here once this family is added to the glossary data file."
        ),
        "fallback": True,
    }


def family_of(title: str) -> str:
    """Map a raw job title to a stable family name."""
    raw = (title or "").strip()
    if not raw:
        return "Unparsed listing"
    original = raw.lower()
    t = original.replace("a.i.", "ai").replace("artificial intelligence", "ai").replace("gen ai", "genai")
    stripped = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    stripped = re.sub(r"\s+", " ", stripped).strip(" -–,")
    hay = t + " " + stripped
    if re.fullmatch(r"multiple roles", stripped):
        return "Multiple roles"
    if len(stripped) < 4 or (not _ROLE_WORD.search(hay) and (_LOCATIONISH.search(stripped) or re.search(r"\b(hybrid|remote|days hybrid|in-office)\b", stripped))):
        return "Unparsed listing"
    for rx, name in _PATTERNS:
        if re.search(rx, hay, re.I):
            return name
    t = stripped
    # Last resort: a cleaned, compressed title so the family is still stable.
    cleaned = re.sub(r"\b(sr|senior|jr|junior|staff|lead|principal|founding|associate|remote|hybrid|contract)\b", " ", t)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned).strip().title()
    return cleaned or "Unparsed listing"


def describe_skill(name, skills=None):
    skills = skills if skills is not None else _load()[0]
    if name in skills:
        st, group, _ = TAXONOMY.get(name, ("UNKNOWN", "other", []))
        return {"id": name, "name": name, "blurb": skills[name]["blurb"], "why": skills[name]["why"],
                "fallback": False, "status": st, "group": group}
    return skill_fallback(name)


_TITLE_ALIASES = {
    "Engineering Manager": "Engineering Leadership",
    "Financial Data Consultant": "Solutions Consultant",
}

def describe_title(family, titles=None):
    titles = titles if titles is not None else _load()[1]
    key = _TITLE_ALIASES.get(family, family)
    if key in titles:
        src = titles[key]
        return {"family": family, "day_to_day": src["day_to_day"],
                "maps": src["maps"], "fallback": False}
    if family in titles:

        return {"family": family, "day_to_day": titles[family]["day_to_day"],
                "maps": titles[family]["maps"], "fallback": False}
    return title_fallback(family)


def _annualize(pay_max, pay_unit, pay_annual=None):
    if pay_annual:
        return float(pay_annual), (pay_unit or "year") == "hour"
    if pay_max is None:
        return None, False
    v = float(pay_max)
    if (pay_unit or "year") == "hour":
        return v * 2080.0, True
    return v, False


def _pay_block(vals, hourly_n=0):
    if len(vals) < PAY_MIN_N:
        return None
    lo, hi, mid = min(vals), max(vals), statistics.median(vals)
    hr = f", including {hourly_n} hourly converted at 2,080 hours/year" if hourly_n else ""
    return {
        "min": int(round(lo)),
        "max": int(round(hi)),
        "median": int(round(mid)),
        "n": len(vals),
        "hourly_n": hourly_n,
        "label": (f"Typical listed pay in this list ({len(vals)} roles{hr}): "
                  f"${lo/1000:.0f}k–${hi/1000:.0f}k, median ${mid/1000:.0f}k"),
    }


def glossary_payload(conn):
    """Full glossary for the UI: every taxonomy skill, every title family in the DB, pay from listed salaries only."""
    skills_src, titles_src = _load()
    skills = [describe_skill(name, skills_src) for name in TAXONOMY]
    # any extra skills in the data file
    for name in skills_src:
        if name not in TAXONOMY:
            skills.append(describe_skill(name, skills_src))

    rows = conn.execute(
        """SELECT title, filter_pass, pay_max, pay_unit, pay_annual
           FROM jobs"""
    ).fetchall()
    buckets = defaultdict(list)
    hourly = Counter()
    counts = Counter()
    passing = Counter()
    examples = defaultdict(list)
    for r in rows:
        fam = family_of(r["title"])
        counts[fam] += 1
        if r["filter_pass"]:
            passing[fam] += 1
        if r["title"] not in examples[fam] and len(examples[fam]) < 6:
            examples[fam].append(r["title"])
        ann, was_hr = _annualize(r["pay_max"], r.get("pay_unit"), r.get("pay_annual"))
        if ann is not None:
            buckets[fam].append(ann)
            if was_hr:
                hourly[fam] += 1

    titles = []
    for fam, n in counts.most_common():
        item = describe_title(fam, titles_src)
        item.update({
            "n": n,
            "n_passing": passing[fam],
            "examples": examples[fam],
            "pay": _pay_block(buckets[fam], hourly[fam]),
        })
        titles.append(item)

    return {
        "skills": skills,
        "titles": titles,
        "skill_by_name": {s["name"]: s for s in skills},
        "title_by_family": {t["family"]: t for t in titles},
    }


def attach_title_family(title, titles_index=None):
    fam = family_of(title)
    return fam

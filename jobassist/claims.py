"""Deterministic claims audit for outreach drafts. No LLM, no network.

audit(text, job, profile_text) -> list of rule results:
    {"id", "label", "status": "pass" | "flag", "message", "matches": [{"text", "start", "end"}], "note"}

A rule is "flag" (amber) when the draft contains a claim she should verify before using it, "pass" (green)
otherwise. Flags are advice, not blocks: she edits the text herself. Nothing here sends anything.

Rules (ids): gpt4o_openai, percentages, company_claims, hybrid_search, guarantee, hallucination_free,
bedrock_prod, dollar_figures.
"""
from __future__ import annotations

import re
from pathlib import Path

RULE_LABELS = {
    "gpt4o_openai": "No GPT-4o / OpenAI claims",
    "percentages": "Percentages are cited in your resume",
    "company_claims": "'Worked with <company>' is in your resume",
    "hybrid_search": "No 'hybrid search' claim",
    "guarantee": "No 'guaranteed' language",
    "hallucination_free": "No 'non-hallucinatory' language",
    "bedrock_prod": "Bedrock not described as production or tested",
    "dollar_figures": "$ figures match the job's pay",
}


def _m(rx_match):
    return {"text": rx_match.group(0), "start": rx_match.start(), "end": rx_match.end()}


def _result(rid, matches, flag_msg, ok_msg, note=None):
    return {"id": rid, "label": RULE_LABELS[rid], "status": "flag" if matches else "pass",
            "message": flag_msg if matches else ok_msg, "matches": matches, "note": note}


def _sentence_bounds(text, pos):
    """Sentence around pos. A '.' only ends a sentence when followed by whitespace (so 'gmail.com' and '$1.5k' do not split)."""
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)|\n", text)]
    s = max([e for e in ends if e <= pos] or [0])
    e = min([e for e in ends if e > pos] or [len(text)])
    return s, e


def _line_with(profile_text, needle, width=48):
    """A short window of the first resume/build line containing `needle`, for the audit note."""
    rx = re.compile(re.escape(needle), re.I)
    for raw in (profile_text or "").splitlines():
        m = rx.search(raw)
        if m:
            line = re.sub(r"\s+", " ", raw).strip()
            m = rx.search(line)
            a, b = max(0, m.start() - width), min(len(line), m.end() + width)
            return ("..." if a else "") + line[a:b].strip() + ("..." if b < len(line) else "")
    return None


# ---- rule: GPT-4o / OpenAI ----
_OPENAI = re.compile(r"gpt[-\s]?4o|gpt[-\s]?\d(?:\.\d)?\b|\bopen\s?ai\b|chat\s?gpt|\bo[134]-(?:mini|preview)\b", re.I)


def rule_openai(text, job, profile_text):
    ms = [_m(x) for x in _OPENAI.finditer(text)]
    note = None
    if ms and re.search(r"gpt[-\s]?4o", profile_text or "", re.I):
        note = ("Your resume lists GPT-4o on past client work, but this assistant runs Gemini with a Claude fallback. "
                "Keep it only if you mean that past work.")
    return _result("gpt4o_openai", ms, "Mentions GPT-4o/OpenAI. This app uses Gemini + Claude.", "No OpenAI/GPT-4o mention.", note)


# ---- rule: percentages ----
_PCT = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?(?:%|percent\b)")


def _norm_num(s):
    f = float(s)
    return str(int(f)) if f == int(f) else str(f)


def profile_percentages(profile_text):
    return {_norm_num(n) for n in re.findall(r"(\d+(?:\.\d+)?)\s?%", profile_text or "")}


def rule_percentages(text, job, profile_text):
    known = profile_percentages(profile_text)
    up_to_known = {_norm_num(n) for n in re.findall(r"\bup\s+to\s+(\d+(?:\.\d+)?)\s?%", profile_text or "", re.I)}
    ms, notes = [], []
    for x in _PCT.finditer(text):
        n = _norm_num(x.group(1))
        before = text[max(0, x.start() - 12):x.start()].lower()
        if n not in known:
            ms.append(_m(x))
        elif n in up_to_known and "up to" not in before:
            ms.append(_m(x))   # resume qualifies this percentage with "up to"; the qualifier was dropped
            notes.append(f"Resume says 'up to {n}%'. Keep the 'up to'.")
        elif n in known:
            line = _line_with(profile_text, f"{n}%", 30)
            if line:
                notes.append(f"{n}% is in your resume: \"{line}\"")
    return _result("percentages", ms, "Percentage not backed by your resume (or missing 'up to').",
                   "No uncited percentages.", " ".join(dict.fromkeys(notes)) or None)


# ---- rule: "worked with <company>" / "<Company> integrations" ----
_NAME = r"([A-Z][\w&.\-]*(?:\s+[A-Z][\w&.\-]*){0,2})"
_CLAIMS = [
    re.compile(r"\b(?:worked|work|working|partnered|collaborated|consulted)\s+(?:with|for|at)\s+" + _NAME),
    re.compile(_NAME + r"\s+integrations?\b"),
    re.compile(r"\bintegrat(?:ed|ing|ion)s?\s+(?:with|into)\s+" + _NAME),
    re.compile(r"\bexperience\s+(?:with|at|on)\s+" + _NAME),
]
_SKIP = {"I", "My", "Our", "The", "Your", "This", "That", "We", "Their", "Hi", "Hello", "Dear", "Thanks", "Best", "Regards",
         "Applied", "AI", "Customer", "Senior", "Staff", "Team", "Teams", "Remote", "Python", "SQL"}


def rule_company_claims(text, job, profile_text):
    prof = (profile_text or "").lower()
    ms, notes, seen = [], [], set()
    for rx in _CLAIMS:
        for x in rx.finditer(text):
            name = x.group(1).strip().rstrip(".,;:")
            words = [w for w in name.split() if w not in _SKIP]
            # Drop trailing sentence-starter capitals ("Addepar Sr" is fine; "Addepar I" is not)
            name = " ".join(words)
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            first = name.split()[0].lower()
            in_resume = name.lower() in prof or first in prof
            if in_resume:
                line = _line_with(profile_text, name.split()[0], 30)
                if line:
                    notes.append(f"{name.split()[0]} appears in your resume: \"{line}\"")
            else:
                ms.append(_m(x))
    return _result("company_claims", ms, "Claims work with a company/tool that is not in your resume.",
                   "Every 'worked with / integrations' claim names something in your resume.",
                   (notes[0] if notes else None))


# ---- rule: hybrid search ----
_HYBRID = re.compile(r"hybrid\s+(?:search|retrieval)", re.I)


def rule_hybrid(text, job, profile_text):
    ms = [_m(x) for x in _HYBRID.finditer(text)]
    note = None
    if ms and re.search(r"hybrid search", profile_text or "", re.I):
        note = "Your RAG prototype build notes do describe hybrid search (vector + keyword, RRF). Say it only about that build."
    return _result("hybrid_search", ms, "Claims hybrid search. Verify it matches what you built.", "No hybrid-search claim.", note)


# ---- rule: guaranteed ----
_GUAR = re.compile(r"\bguarantee[sd]?\b|\bguaranteeing\b|\b100\s?%\s+(?:accurate|reliable|safe)\b", re.I)


def rule_guarantee(text, job, profile_text):
    ms = [_m(x) for x in _GUAR.finditer(text)]
    return _result("guarantee", ms, "Promises a guarantee. Soften it.", "No guarantee language.")


# ---- rule: non-hallucinatory ----
_HALL = re.compile(r"non[-\s]?hallucinat\w*|hallucination[-\s]?(?:free|proof)|(?:zero|no|without)\s+hallucinations?|eliminat\w+\s+hallucinations?", re.I)


def rule_hallucination(text, job, profile_text):
    ms = [_m(x) for x in _HALL.finditer(text)]
    return _result("hallucination_free", ms, "Claims no hallucinations. Say 'grounded, with cited sources'.", "No hallucination-free claim.")


# ---- rule: Bedrock as production / tested ----
_BEDROCK = re.compile(r"\bbedrock\b", re.I)
_BED_PROD = re.compile(r"\b(?:production|prod|deployed|tested|battle[-\s]tested|live|in use|running|shipped|proven|hands[-\s]on|expert\w*|experience[d]?)\b", re.I)
_BED_HEDGE = re.compile(r"\b(?:untested|not (?:yet )?tested|wired|not (?:yet )?(?:in )?production|haven'?t tested|no aws|pending|next|planned|will)\b", re.I)


def rule_bedrock(text, job, profile_text):
    ms, seen = [], set()
    for x in _BEDROCK.finditer(text):
        s, e = _sentence_bounds(text, x.start())
        if (s, e) in seen:
            continue
        seen.add((s, e))
        sent = text[s:e]
        p = _BED_PROD.search(sent)
        if p and not _BED_HEDGE.search(sent):
            a, b = min(x.start(), s + p.start()), max(x.end(), s + p.end())
            ms.append({"text": text[a:b], "start": a, "end": b})
    note = "Your build notes: Bedrock is wired but untested without AWS credentials." if ms else None
    return _result("bedrock_prod", ms, "Describes Bedrock as production/tested. It is wired but untested.", "No Bedrock production/tested claim.", note)


# ---- rule: $ figures ----
_DOLLAR = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([kKmM])?\b(?:\s?\+)?")


def dollar_value(num, suffix):
    v = float(num.replace(",", ""))
    if suffix:
        v *= 1000 if suffix.lower() == "k" else 1_000_000
    return v


def job_pay_values(job):
    out = set()
    for k in ("pay_min", "pay_max", "pay_annual"):
        v = (job or {}).get(k)
        if v is not None:
            out.add(float(v))
    return out


def rule_dollars(text, job, profile_text):
    allowed = job_pay_values(job)
    resume_vals = set()
    for n, sfx in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s?([kKmM])?", profile_text or ""):
        resume_vals.add(dollar_value(n, sfx))
    ms, notes = [], []
    for x in _DOLLAR.finditer(text):
        v = dollar_value(x.group(1), x.group(2))
        if any(abs(v - a) <= max(1.0, a * 0.005) for a in allowed):
            continue
        if v in resume_vals:
            notes.append(f"${x.group(1)}{x.group(2) or ''} is a figure from your resume, not this job's pay.")
            continue
        ms.append(_m(x))
    if not allowed and not ms and not notes:
        pass
    ok = "No $ figures." if not _DOLLAR.search(text) else "All $ figures match the posting's pay (or your resume)."
    return _result("dollar_figures", ms, "$ figure does not match this job's listed pay.", ok, " ".join(dict.fromkeys(notes)) or None)


RULES = [rule_openai, rule_percentages, rule_company_claims, rule_hybrid, rule_guarantee,
         rule_hallucination, rule_bedrock, rule_dollars]


def audit(text, job=None, profile_text=""):
    """Run every rule. Pure function: same inputs, same output."""
    text = text or ""
    return [r(text, job or {}, profile_text or "") for r in RULES]


def summary(results):
    flags = [r["id"] for r in results if r["status"] == "flag"]
    return {"flags": len(flags), "passed": len(results) - len(flags), "flagged_rules": flags}


def load_profile_text(cfg):
    """Resume + builds text (the only sources a claim may be cited from)."""
    parts = []
    for fn in ("resume.txt", "builds.txt"):
        p = Path(cfg.profile_dir) / fn
        if p.exists():
            parts.append(p.read_text())
    return "\n".join(parts)

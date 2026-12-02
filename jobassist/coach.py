"""Per-job company profile, role explainer, fit/gaps, interview prep, and outreach drafts.

Company facts are taken only from public sources (or a cached row) and are stored
with source links. Missing fields stay null — nothing is invented.

Interview prep and outreach emails are AI-generated from the owner's
resume/build lines plus the job and any sourced company facts. They are
drafts only: there is no send path. The signature uses the local owner
profile and never includes a phone number.
"""
from __future__ import annotations

import json, re, html
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from .glossary import family_of, describe_title, describe_skill, glossary_payload, PAY_MIN_N
from .normalize import norm_company, PHONE
from .policy import PHONE as POLICY_PHONE
from .skills import TAXONOMY
from langsmith import traceable
from .score import load_profile_lines
from .owner import owner
from .tracing import job_inputs

def _id():
    return owner()

OWNER = owner()["name"]
OWNER_EMAIL = owner()["email"]
OWNER_PLACE = owner()["place"]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS company_profiles (
    company_key text PRIMARY KEY,
    display_name text NOT NULL,
    profile jsonb NOT NULL,
    sources jsonb NOT NULL DEFAULT '[]',
    is_staffing boolean,
    fetched_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS job_briefs (
    job_id text PRIMARY KEY,
    brief jsonb NOT NULL,
    model text,
    generated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS outreach_drafts (
    job_id text NOT NULL,
    kind text NOT NULL,
    subject text,
    body text NOT NULL,
    model text,
    provider text,
    fallback_reason text,
    generated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (job_id, kind)
);
"""


def ensure_coach_tables(conn):
    conn.execute(SCHEMA_SQL)


def _strip_phones(s):
    if not s:
        return s
    if not isinstance(s, str):
        return s
    s = PHONE.sub("[phone removed]", s)
    s = POLICY_PHONE.sub("[phone removed]", s)
    # bare 10-digit sequences that look like US numbers
    s = re.sub(r"(?<!\d)(\+?1[\s.-]?)?\d{3}[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)", "[phone removed]", s)
    return s


def _walk_strip(obj):
    if isinstance(obj, str):
        return _strip_phones(obj)
    if isinstance(obj, list):
        return [_walk_strip(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _walk_strip(v) for k, v in obj.items()}
    return obj


def _seniority(title):
    t = (title or "").lower()
    if re.search(r"\b(intern|internship|apprentice|new grad)\b", t):
        return "Intern / early career"
    if re.search(r"\bprincipal\b", t):
        return "Principal"
    if re.search(r"\bstaff\b", t):
        return "Staff"
    if re.search(r"\b(founding)\b", t):
        return "Founding"
    if re.search(r"\b(head of|director|vp|vice president)\b", t):
        return "Director / VP"
    if re.search(r"\b(lead|manager)\b", t):
        return "Lead / Manager"
    if re.search(r"\b(sr\.?|senior)\b", t):
        return "Senior"
    if re.search(r"\b(jr\.?|junior|associate)\b", t):
        return "Junior / Associate"
    return "Not specified in the title"


def get_company_profile(conn, company):
    ensure_coach_tables(conn)
    key = norm_company(company)
    if not key:
        return None
    r = conn.execute("SELECT * FROM company_profiles WHERE company_key=%s", (key,)).fetchone()
    return dict(r) if r else None


def upsert_company_profile(conn, company, profile, sources, is_staffing=None):
    ensure_coach_tables(conn)
    key = norm_company(company)
    profile = _walk_strip(profile or {})
    sources = _walk_strip(sources or [])
    if is_staffing is None:
        is_staffing = profile.get("employer_type") in ("staffing", "recruiter")
    conn.execute(
        """INSERT INTO company_profiles (company_key, display_name, profile, sources, is_staffing, fetched_at)
           VALUES (%s,%s,%s,%s,%s, now())
           ON CONFLICT (company_key) DO UPDATE SET
             display_name=EXCLUDED.display_name, profile=EXCLUDED.profile,
             sources=EXCLUDED.sources, is_staffing=EXCLUDED.is_staffing, fetched_at=now()""",
        (key, company, json.dumps(profile), json.dumps(sources), is_staffing),
    )
    return get_company_profile(conn, company)


def get_brief(conn, job_id):
    ensure_coach_tables(conn)
    r = conn.execute("SELECT * FROM job_briefs WHERE job_id=%s", (job_id,)).fetchone()
    return dict(r) if r else None


def _save_brief(conn, job_id, brief, model):
    ensure_coach_tables(conn)
    brief = _walk_strip(brief)
    conn.execute(
        """INSERT INTO job_briefs (job_id, brief, model, generated_at) VALUES (%s,%s,%s, now())
           ON CONFLICT (job_id) DO UPDATE SET brief=EXCLUDED.brief, model=EXCLUDED.model, generated_at=now()""",
        (job_id, json.dumps(brief), model),
    )
    return get_brief(conn, job_id)


# ----- company research (GET only; extract only from fetched text) -----
_UA = "JobSearchAssistant/1.0 (local; read-only research; +https://christina-henke-rea.vercel.app)"


def _fetch(url, timeout=12):
    try:
        r = httpx.get(url, timeout=timeout, follow_redirects=True,
                      headers={"User-Agent": _UA, "Accept": "text/html,application/json"})
        if r.status_code >= 400:
            return None, r.status_code
        text = r.text or ""
        return text[:20000], r.status_code
    except Exception:
        return None, None


def _guess_sites(company):
    token = re.sub(r"[^a-z0-9]+", "", (company or "").lower())
    if not token or len(token) < 3:
        return []
    return [f"https://www.{token}.com", f"https://{token}.com", f"https://www.{token}.io"]


def research_company(conn, company, cfg, prefetched_sources=None):
    """Build a sourced profile. prefabricated sources (url, title, text) may be supplied
    from an external search (e.g. Firecrawl) and will be used as the evidence set.

    Fields not supported by the sources remain null. Never invents.
    """
    name = (company or "").strip()
    if not name or name.lower() in {"multiple roles", "n/a", "unknown"}:
        profile = {"what_they_do": None, "note": "No company name to research.", "employer_type": "unknown"}
        return upsert_company_profile(conn, name or "unknown", profile, [], False)

    sources = []
    if prefetched_sources:
        for s in prefetched_sources:
            url, title, text = s.get("url"), s.get("title") or "", (s.get("text") or s.get("description") or "")
            if url and text:
                sources.append({"url": url, "title": title, "text": text[:6000], "used_for": "public web"})

    if not sources:
        for url in _guess_sites(name)[:2]:
            text, status = _fetch(url)
            if text and status == 200:
                sources.append({"url": url, "title": f"{name} website", "text": text[:6000], "used_for": "guessed official site"})
                break

    if not sources:
        profile = {
            "what_they_do": None, "industry": None, "size": None, "hq": None,
            "funding_or_public": None, "employer_type": "unknown", "employer_type_reason": None,
            "glassdoor": None, "website": None,
            "note": "Not enough public sources could be fetched to describe this company. Nothing was invented.",
        }
        return upsert_company_profile(conn, name, profile, [], None)

    excerpts = "\n\n".join(
        f"SOURCE {i+1}: {s['title']} ({s['url']})\n{s['text'][:3500]}" for i, s in enumerate(sources)
    )
    system = (
        "You extract company facts for a job-search brief. Use ONLY the source excerpts provided. "
        "If a field is not clearly supported, return null for it. Never guess or fill from memory. "
        "Do not include any phone numbers. Return JSON only with keys: "
        "what_they_do, industry, size, hq, funding_or_public, employer_type, employer_type_reason, "
        "website, glassdoor (object with rating, n_reviews, url — or null if not in the sources). "
        "employer_type must be one of: direct, staffing, recruiter, unknown. "
        "Staffing/recruiter only if a source says they are a staffing firm, recruiting agency, "
        "or submit contractors to other employers. Quote the supporting phrase in employer_type_reason. "
        "glassdoor must be null unless a Glassdoor rating or URL is actually in the sources."
    )
    user = f"Company name: {name}\n\n{excerpts}"
    from . import llm
    try:
        out, meta = llm.chat_json(cfg, system, user, max_tokens=800, purpose="company_profile")
    except Exception as e:
        profile = {
            "what_they_do": None, "note": f"Sources were fetched but could not be structured ({type(e).__name__}). "
            "See the source links; nothing was invented.",
            "employer_type": "unknown",
        }
        clean_sources = [{"url": s["url"], "title": s["title"], "used_for": s.get("used_for")} for s in sources]
        return upsert_company_profile(conn, name, profile, clean_sources, None)

    allowed_type = out.get("employer_type") if out.get("employer_type") in ("direct", "staffing", "recruiter", "unknown") else "unknown"
    gd = out.get("glassdoor") if isinstance(out.get("glassdoor"), dict) and (out["glassdoor"].get("url") or out["glassdoor"].get("rating")) else None
    profile = {
        "what_they_do": out.get("what_they_do"),
        "industry": out.get("industry"),
        "size": out.get("size"),
        "hq": out.get("hq"),
        "funding_or_public": out.get("funding_or_public"),
        "employer_type": allowed_type,
        "employer_type_reason": out.get("employer_type_reason") if allowed_type in ("staffing", "recruiter") else out.get("employer_type_reason"),
        "website": out.get("website"),
        "glassdoor": gd,
        "note": "Facts below were extracted from the listed sources only. Fields that were not in those sources are omitted.",
        "extracted_by": meta.get("model"),
    }
    clean_sources = [{"url": s["url"], "title": s["title"], "used_for": s.get("used_for")} for s in sources]
    return upsert_company_profile(conn, name, profile, clean_sources, allowed_type in ("staffing", "recruiter"))


def role_explainer(job, glossary=None):
    fam = family_of(job["title"])
    info = describe_title(fam)
    pay = None
    if glossary and fam in (glossary.get("title_by_family") or {}):
        pay = glossary["title_by_family"][fam].get("pay")
    this_pay = None
    if job.get("pay_max") is not None:
        if job.get("pay_unit") == "hour":
            this_pay = f"This posting lists ${float(job['pay_max']):.0f}/hr."
        else:
            this_pay = f"This posting lists ${float(job['pay_max'])/1000:.0f}k."
    elif job.get("pay_estimate"):
        this_pay = (f"This posting does not list pay; the assistant estimates "
                    f"~${float(job['pay_estimate'])/1000:.0f}k from similar roles (estimate only).")
    return {
        "family": fam,
        "seniority": _seniority(job["title"]),
        "day_to_day": info["day_to_day"],
        "maps": info["maps"],
        "family_pay": pay,
        "this_posting_pay": this_pay,
        "fallback": info.get("fallback", False),
        "source": "glossary+db",
    }


def _gap_advice(skill):
    d = describe_skill(skill)
    extra = {
        "AWS": "A small personal deploy (Lambda or Bedrock, documented in your portfolio) is enough to talk to in interviews.",
        "Azure": "Same idea: one visible Azure OpenAI or Functions project you can walk through.",
        "CI/CD": "Add a GitHub Actions workflow to one of your existing repos and mention it as the release path.",
        "LangSmith / observability": "Trace one agent (LangSmith or Langfuse) and keep a screenshot or write-up of a real run.",
        "Knowledge graphs / Neo4j": "A short GraphRAG prototype on a domain you already know (portfolio accounting or ads) would close this.",
        "Docker / Kubernetes": "Containerize one existing Python agent; Kubernetes can wait unless the JD requires it.",
        "Fine-tuning / ML training": "If the JD is really about training, it may be a stretch. If they mean applied LLM apps, say so and steer to agents/RAG.",
        "Data platforms (Spark/Snowflake/Databricks)": "Lean on your ETL/SQL story and be honest that those named platforms are new.",
        "Terraform / IaC": "Optional until you are deploying on a cloud account; a single Terraform file for one service is a start.",
        "MLOps": "Talk about how you already ship and evaluate agents; name the missing production-ML tools honestly.",
    }
    return {"skill": skill, "blurb": d["blurb"], "why": d["why"], "how_to_address": extra.get(skill, "Read how they use it in the JD and decide whether a short, visible project would close the gap."), "status": d.get("status")}


def fit_section(job):
    fit = job.get("fit") or {}
    matched = []
    for m in fit.get("matched") or []:
        d = describe_skill(m["skill"])
        matched.append({
            "skill": m["skill"], "status": m.get("status"),
            "blurb": d["blurb"], "why": d["why"],
            "jd": m.get("jd"),
            "resume_lines": [c.get("text") for c in (m.get("cite") or [])],
        })
    gaps = [_gap_advice(g["skill"] if isinstance(g, dict) else g) for g in (fit.get("gaps") or [])]
    have = [m["skill"] for m in matched if m.get("status") == "HAVE"]
    partial = [m["skill"] for m in matched if m.get("status") == "PARTIAL"]
    gap_names = [g["skill"] for g in gaps]
    bits = []
    if have:
        bits.append("You already have " + ", ".join(have[:8]) + ("." if len(have) <= 8 else ", and more."))
    if partial:
        bits.append("Partial overlap on " + ", ".join(partial) + ".")
    if gap_names:
        bits.append("The main gaps to address or probe: " + ", ".join(gap_names[:6]) + ".")
    else:
        bits.append("No taxonomy gaps were flagged on this posting.")
    return {"summary": " ".join(bits), "matched": matched, "gaps": gaps, "source": "resume-match"}


def _profile_text(cfg, limit=40):
    lines = load_profile_lines(cfg)
    # prefer shorter high-signal lines
    out = []
    for i, l in enumerate(lines[:limit], 1):
        out.append(f"[P{i}] ({l['kind']}) {l['text'][:400]}")
    return "\n".join(out)


INTERVIEW_SYS = f"""You are an interview coach for {OWNER}, an AI engineer in {OWNER_PLACE}.
You write drafts and advice only. You never send email, apply, or contact anyone.
Use ONLY the resume/build lines and the job/company facts provided. Do not invent employers, dates, metrics, or tools she did not list.
Never include a phone number. If you would add a signature, use only her name and {OWNER_EMAIL}.
Return JSON with:
{{
  "stages": ["likely interview stages, 3-6 short items"],
  "questions": [{{"q": "question", "type": "technical"|"behavioral", "star": {{"situation": "", "task": "", "action": "", "result": ""}}, "from_resume": "which provided line(s) this draws on"}}]  (8-10 questions, mix of technical and behavioral),
  "ask_them": ["questions she should ask them, 5-7, specific to this role and company"],
  "red_flags": ["things to probe, 3-6"]
}}
STAR talking points must be grounded in the provided background (real metrics only if they appear there, e.g. 85% time cut, 50+ implementations, $20,000+ deployments). If a company fact is missing, say so rather than guessing.
"""

OUTREACH_SYS = f"""You write outreach drafts for {OWNER} ({OWNER_EMAIL}, {OWNER_PLACE}).
Drafts only — nothing is sent. Never include a phone number. Do not invent facts, employers, or metrics.
Be short, specific, and confident. Each message needs one concrete proof point from the provided background and a clear ask.
Use the owner's full name, {OWNER}, in signatures. Email is OK; no phone, no 'cell', no 'mobile'.
Return JSON:
{{
  "cold_email": {{"subject": "", "body": "", "timing": "when to send and why"}},
  "linkedin_note": {{"body": "under 300 characters", "chars": 0, "timing": ""}},
  "referral_ask": {{"subject": "", "body": "to a person in her network who might refer her", "timing": ""}},
  "recruiter_reply": {{"subject": "", "body": "reply if a recruiter already wrote, or a first reply to a recruiter outreach", "timing": ""}},
  "thank_you": {{"subject": "", "body": "after an interview", "timing": "within 24 hours of the interview"}},
  "follow_up": {{"when": "if no reply, when to follow up", "body": "short follow-up note"}},
  "negotiation": {{"pointers": ["2-5 pointers using the real pay context provided"], "pay_context": "restate only the provided pay figures"}}
}}
linkedin_note.body MUST be <= 300 characters. Count carefully.
If the company appears to be a staffing/recruiting firm, say so in the recruiter_reply and cold email (address them as a recruiter, ask who the end client is) and do not pretend it is the product company.
"""


def _brief_outputs(outputs):
    if not isinstance(outputs, dict):
        return {"ok": bool(outputs)}
    return {"ok": True, "model": outputs.get("model")}


@traceable(name="generate_brief", run_type="chain", process_inputs=job_inputs, process_outputs=_brief_outputs)
def generate_brief(conn, job, cfg, company_row=None, glossary=None, force=False):
    """Build the per-job coaching brief. Company research is not run here unless a row is passed."""
    existing = get_brief(conn, job["id"])
    if existing and not force:
        return existing

    glossary = glossary or glossary_payload(conn)
    role = role_explainer(job, glossary)
    fit = fit_section(job)
    company_bit = ""
    staffing = False
    if company_row:
        p = company_row.get("profile") or {}
        if isinstance(p, str):
            p = json.loads(p)
        staffing = bool(company_row.get("is_staffing") or p.get("employer_type") in ("staffing", "recruiter"))
        company_bit = json.dumps({
            "name": company_row.get("display_name"),
            "profile": {k: p.get(k) for k in ("what_they_do", "industry", "size", "hq", "funding_or_public", "employer_type", "employer_type_reason")},
            "sources": company_row.get("sources"),
        }, default=str)[:2500]

    pay_context = role.get("this_posting_pay") or "This posting does not list pay."
    if role.get("family_pay"):
        pay_context += " " + role["family_pay"]["label"]
    profile = _profile_text(cfg, 36)
    jd = (job.get("description") or "")[:2500]
    base = (f"JOB: {job['title']} at {job.get('company')}\n"
            f"Location: {job.get('location')} | track {job.get('track')} | fit {job.get('fit_score')}\n"
            f"Pay context: {pay_context}\n"
            f"Staffing/recruiter?: {staffing}\n"
            f"Role family: {role['family']} ({role['seniority']})\n"
            f"Company profile (sourced, may be incomplete):\n{company_bit or 'No sourced company profile yet.'}\n\n"
            f"JD (truncated):\n{jd}\n\n"
            f"Matched skills: {[m['skill'] for m in fit['matched']]}\n"
            f"Gaps: {[g['skill'] for g in fit['gaps']]}\n\n"
            f"Resume/build lines:\n{profile}")

    from . import llm
    import time as _time
    interview, outreach, model, errs = None, None, None, []

    def _llm(system, user, max_tokens, label):
        last = None
        for attempt in range(4):
            try:
                return llm.chat_json(cfg, system, user, max_tokens=max_tokens, purpose=label)
            except Exception as e:
                last = e
                msg = str(e)
                retryable = "429" in msg or "RESOURCE_EXHAUSTED" in msg or "503" in msg or "UNAVAILABLE" in msg
                if retryable and attempt < 3:
                    wait = 20 * (attempt + 1)
                    _time.sleep(wait)
                    continue
                raise last

    try:
        interview, meta_i = _llm(INTERVIEW_SYS, base, 3500, "interview_prep")
        model = meta_i.get("model")
    except Exception as e:
        errs.append(f"interview: {type(e).__name__}: {e}")
        interview = {"stages": [], "questions": [], "ask_them": [], "red_flags": [], "error": str(e)[:200]}
    try:
        outreach, meta_o = _llm(OUTREACH_SYS, base, 2500, "outreach_draft")
        model = model or meta_o.get("model")
    except Exception as e:
        errs.append(f"outreach: {type(e).__name__}: {e}")
        outreach = {"error": str(e)[:200]}

    # enforce LinkedIn length and no-phone, and tag sources
    if isinstance(outreach, dict) and isinstance(outreach.get("linkedin_note"), dict):
        body = outreach["linkedin_note"].get("body") or ""
        if len(body) > 300:
            outreach["linkedin_note"]["body"] = body[:297].rstrip() + "…"
        outreach["linkedin_note"]["chars"] = len(outreach["linkedin_note"]["body"])

    brief = {
        "role": role,
        "fit": fit,
        "interview": {**(interview or {}), "source": "ai", "model": model},
        "outreach": {**(outreach or {}), "source": "ai", "model": model},
        "company_is_staffing": staffing,
        "errors": errs,
        "disclaimer": (
            "Role copy and typical pay come from the glossary and listed salaries in this database. "
            "Fit and gaps come from your resume match. Interview questions, STAR points, and outreach "
            "emails are AI-generated drafts grounded in those materials — review them before you use them. "
            "Nothing is sent or submitted."
        ),
    }
    return _save_brief(conn, job["id"], brief, model)


def pregenerate_top(conn, cfg, n=10, research=True, log=None):
    """Generate company profiles (if research) and briefs for the current top N passing jobs."""
    ensure_coach_tables(conn)
    rows = conn.execute(
        """SELECT j.* FROM jobs j WHERE j.filter_pass ORDER BY j.fit_score DESC NULLS LAST LIMIT %s""", (n,)
    ).fetchall()
    glossary = glossary_payload(conn)
    out = []
    for r in rows:
        job = dict(r)
        rec = {"id": job["id"], "title": job["title"], "company": job["company"]}
        try:
            company_row = get_company_profile(conn, job["company"])
            if research and not company_row:
                company_row = research_company(conn, job["company"], cfg)
            rec["company_cached"] = bool(company_row)
            saved = generate_brief(conn, job, cfg, company_row=company_row, glossary=glossary, force=True)
            rec["brief"] = True
            rec["model"] = saved.get("model")
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
        out.append(rec)
        if log:
            log(rec)
    return out


# ---------------------------------------------------------------------------
# Outreach Studio: one draft per type, generated through llm.chat_json (Gemini, Claude fallback;
# every call is logged to llm_calls with purpose "outreach_studio_<kind>"). Drafts only: no send path.
# ---------------------------------------------------------------------------
DRAFT_KINDS = {
    "hiring_manager": {"label": "Hiring manager email", "subject": True,
                       "ask": "A short cold email to the hiring manager for this role: one concrete proof point from the background, one clear ask (a 15-minute conversation). 90-140 words."},
    "linkedin": {"label": "LinkedIn note", "subject": False, "limit": 300,
                 "ask": "A LinkedIn connection note. HARD LIMIT: 300 characters including spaces. One proof point, one soft ask."},
    "recruiter_reply": {"label": "Recruiter reply", "subject": True,
                        "ask": "A reply to a recruiter who contacted her about this role. Confirm interest, state fit in one or two lines, and ask for the pay range and (if the company is a staffing firm) who the end client is. 70-120 words."},
    "referral": {"label": "Referral ask", "subject": True,
                 "ask": "A message to someone in her network who might refer her to this company. Warm, brief, specific about why this role fits, and easy to say no to. 80-120 words."},
}

DRAFT_SYS = f"""You write one outreach draft for {OWNER} ({OWNER_EMAIL}, {OWNER_PLACE}).
Drafts only. Nothing is sent. Never include a phone number. Sign with her full name, {OWNER}; email is allowed.
Use ONLY the resume/build lines and job facts provided. Do not invent employers, metrics, tools, dates or pay figures.
Hard rules for factual claims:
- Her LLM stack in the builds is Gemini with a Claude fallback. Do not say she or the app uses OpenAI or GPT-4o.
- AWS Bedrock is wired but untested. Do not describe it as production or tested.
- Do not use the words guaranteed, non-hallucinatory, or hybrid search.
- Only quote a percentage if it appears in the provided lines, and keep its qualifier (resume says "up to 85%").
- Only name a company she worked with if it appears in the provided lines. Quote pay only if given below, exactly.
- Describe grounding as "cites the source chunks it used", never as hallucination-free.
Return JSON: {{"subject": "subject line, or empty string for a LinkedIn note", "body": "the message text"}}
"""


def _draft_context(conn, job, cfg):
    glossary = glossary_payload(conn)
    role = role_explainer(job, glossary)
    fit = fit_section(job)
    company_row = get_company_profile(conn, job["company"])
    staffing, company_bit = False, ""
    if company_row:
        p = company_row.get("profile") or {}
        if isinstance(p, str):
            p = json.loads(p)
        staffing = bool(company_row.get("is_staffing") or p.get("employer_type") in ("staffing", "recruiter"))
        company_bit = json.dumps({k: p.get(k) for k in ("what_they_do", "industry", "size", "employer_type")}, default=str)[:1200]
    pay = job_pay_text(job)
    return (f"JOB: {job['title']} at {job.get('company')}\n"
            f"Location: {job.get('location')}\nListed pay: {pay}\n"
            f"Staffing/recruiter firm?: {staffing}\n"
            f"Company facts (sourced, may be incomplete): {company_bit or 'none'}\n"
            f"JD (truncated):\n{(job.get('description') or '')[:2000]}\n\n"
            f"Matched skills: {[m['skill'] for m in fit['matched']]}\nGaps (do not claim these): {[g['skill'] for g in fit['gaps']]}\n\n"
            f"Resume/build lines:\n{_profile_text(cfg, 40)}")


def job_pay_text(job):
    lo, hi, unit = job.get("pay_min"), job.get("pay_max"), job.get("pay_unit")
    if hi is None:
        return "not listed"
    if unit == "hour":
        return f"${float(lo or hi):g}-${float(hi):g}/hr" if lo else f"${float(hi):g}/hr"
    f = lambda v: f"${float(v)/1000:g}k"
    return f"{f(lo)}-{f(hi)}/year" if lo and float(lo) != float(hi) else f"{f(hi)}/year"


def get_draft(conn, job_id, kind):
    ensure_coach_tables(conn)
    r = conn.execute("SELECT * FROM outreach_drafts WHERE job_id=%s AND kind=%s", (job_id, kind)).fetchone()
    return dict(r) if r else None


def list_drafts(conn, job_id):
    ensure_coach_tables(conn)
    return {r["kind"]: dict(r) for r in conn.execute("SELECT * FROM outreach_drafts WHERE job_id=%s", (job_id,)).fetchall()}


def _draft_outputs(outputs):
    if not isinstance(outputs, dict):
        return {"ok": bool(outputs)}
    return {"ok": True, "kind": outputs.get("kind"), "model": outputs.get("model")}


@traceable(name="generate_draft", run_type="chain", process_inputs=job_inputs, process_outputs=_draft_outputs)
def generate_draft(conn, job, cfg, kind):
    """Generate one draft of `kind` and cache it. Raises on LLM failure (caller shows the error)."""
    from . import llm
    spec = DRAFT_KINDS[kind]
    ctx = _draft_context(conn, job, cfg)
    user = f"{ctx}\n\nWRITE: {spec['ask']}"
    out, meta = llm.chat_json(cfg, DRAFT_SYS, user, max_tokens=1200, purpose=f"outreach_studio_{kind}")
    body = _strip_phones(str(out.get("body") or out.get("_raw") or "")).strip()
    limit = spec.get("limit")
    if limit and len(body) > limit:
        out2, meta2 = llm.chat_json(cfg, DRAFT_SYS, f"{user}\n\nYour draft was {len(body)} characters. Rewrite it in under {limit - 20} characters:\n{body}",
                                    max_tokens=600, purpose=f"outreach_studio_{kind}")
        b2 = _strip_phones(str(out2.get("body") or "")).strip()
        if b2 and len(b2) < len(body):
            body, meta = b2, meta2
    subject = _strip_phones(str(out.get("subject") or "")).strip() if spec["subject"] else ""
    ensure_coach_tables(conn)
    conn.execute("""INSERT INTO outreach_drafts (job_id, kind, subject, body, model, provider, fallback_reason, generated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s, now())
                    ON CONFLICT (job_id, kind) DO UPDATE SET subject=EXCLUDED.subject, body=EXCLUDED.body, model=EXCLUDED.model,
                    provider=EXCLUDED.provider, fallback_reason=EXCLUDED.fallback_reason, generated_at=now()""",
                 (job["id"], kind, subject, body, meta.get("model"), meta.get("provider"), meta.get("fallback_reason")))
    return get_draft(conn, job["id"], kind)

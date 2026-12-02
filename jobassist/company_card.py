"""Sourced company card for the details panel. Never invents facts.

Builds a cached enrichment row (payload + sources + fetched_at) from
stored company_profiles, job_sightings, recruiter contacts, and job rows.
Missing fields stay empty and are shown as “Not found” in the UI.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from .contacts import contact_map, posting_url
from .normalize import norm_company

SCHEMA = """
CREATE TABLE IF NOT EXISTS company_enrichment (
  company_key text PRIMARY KEY,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  sources jsonb NOT NULL DEFAULT '[]'::jsonb,
  fetched_at timestamptz NOT NULL DEFAULT now()
);
"""


def ensure_company_enrichment(conn):
    conn.execute(SCHEMA)


def _txt(v):
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


def _as_dict(v):
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            out = json.loads(v)
            return out if isinstance(out, dict) else {}
        except Exception:
            return {}
    return {}


def _as_list(v):
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            out = json.loads(v)
            return out if isinstance(out, list) else []
        except Exception:
            return []
    return []


def _safe_url(url):
    return posting_url(url)


def _host(url):
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def _classify_source(item):
    """Turn a stored source (url or {url,title}) into a typed link. No new facts."""
    if isinstance(item, str):
        url, title = item, ""
    elif isinstance(item, dict):
        url, title = item.get("url") or "", item.get("title") or ""
    else:
        return None
    url = _safe_url(url)
    if not url:
        return None
    host = _host(url)
    path = ""
    try:
        path = (urlparse(url).path or "").lower()
    except Exception:
        pass
    blob = f"{host} {path} {title}".lower()
    kind = "page"
    if "linkedin.com" in host and "/company" in path:
        kind = "linkedin"
    elif "linkedin.com" in host:
        kind = "linkedin"
    elif "glassdoor." in host:
        kind = "glassdoor"
    elif re.search(r"careers|current-openings|jobs|hiring|hire-now|looking-to-hire|/job", blob):
        kind = "careers"
    elif re.search(r"/news|/press|/insights|/blog|/article|/media", path) or re.search(r"\b(news|press|insights)\b", title.lower()):
        kind = "news"
    return {"url": url, "title": title or None, "kind": kind, "host": host}


def _remote_label(scope, n):
    names = {"us": "Remote (US)", "global": "Remote (global)", "non_us": "Remote (outside US)", "onsite": "On-site", "unknown": "not stated"}
    label = names.get(scope) or (scope or "not stated")
    return f"{label}: {n} job{'s' if n != 1 else ''}" if n else label


def build_company_card(conn, company: str, fixtures_dir: str | None = None) -> dict:
    """Assemble a sourced card and upsert the enrichment cache. Does not research or invent."""
    ensure_company_enrichment(conn)
    name = (company or "").strip()
    key = norm_company(name)
    empty = {
        "name": name, "display_name": name or None, "company_key": key or None,
        "what_they_do": None, "size": None, "funding": None, "hq": None, "remote_policy": None,
        "industry": None, "employer_type": None, "note": None,
        "glassdoor": None, "culture": None, "news": [], "tech_stack": [],
        "website": None, "careers": None, "linkedin": None,
        "contacts": [], "jobs": 0, "best_fit": None,
        "sources": [], "fetched_at": None, "has_profile": False,
    }
    if not key:
        return empty

    from .coach import get_company_profile
    row = get_company_profile(conn, name)
    profile = _as_dict(row["profile"]) if row else {}
    raw_sources = _as_list(row["sources"] if row else [])
    links = [c for c in (_classify_source(s) for s in raw_sources) if c]

    website = _safe_url(profile.get("website"))
    if website and any(b in website for b in ("dice.com", "wellfound.com", "linkedin.com", "efinancialcareers")):
        website = None
    boards = ("dice.com", "wellfound.com", "linkedin.com/jobs", "news.ycombinator.com", "efinancialcareers")
    links = [l for l in links if not any(b in (l["url"] or "") for b in boards)]
    careers = next((l for l in links if l["kind"] == "careers"), None)
    linkedin = next((l for l in links if l["kind"] == "linkedin" and "/company/" in l["url"]), None)
    if _safe_url(profile.get("careers_url")):
        careers = {"url": _safe_url(profile.get("careers_url"))}
    if _safe_url(profile.get("linkedin_url")):
        linkedin = {"url": _safe_url(profile.get("linkedin_url"))}
    # Job-board pages are not the company's own careers or LinkedIn page.
    board_li = re.compile(r"linkedin\.com/company/(dice|wellfound|angellist|linkedin|ycombinator|efinancialcareers)\b", re.I)
    if careers and any(b in careers["url"] for b in boards):
        careers = None
    if linkedin and board_li.search(linkedin["url"]):
        linkedin = None
    # Official site from profile or a non-special source
    if not website:
        for l in links:
            if l["kind"] == "page" and "linkedin.com" not in (l.get("host") or ""):
                website = l["url"]
                break
    news = []
    for n_ in profile.get("news") or []:
        if isinstance(n_, dict) and _safe_url(n_.get("url")) and len(news) < 3:
            news.append({"title": n_.get("title") or "Article", "url": n_["url"], "source": n_.get("source"), "date": n_.get("date")})
    for l in ([] if news else links):
        if l["kind"] == "news":
            news.append({"title": l["title"] or l["host"] or "Article", "url": l["url"], "source": l["host"]})
        if len(news) >= 3:
            break

    gd = profile.get("glassdoor") if isinstance(profile.get("glassdoor"), dict) else None
    if gd and not (gd.get("url") or gd.get("rating") or gd.get("n_reviews")):
        gd = None
    culture = _txt(profile.get("culture") or profile.get("culture_notes"))
    tech = profile.get("tech_stack") if isinstance(profile.get("tech_stack"), list) else []
    tech = [t for t in tech if isinstance(t, str) and t.strip()]

    jobs = conn.execute(
        """SELECT count(*) n, max(fit_score) best,
                  count(*) FILTER (WHERE remote_scope = 'us') us,
                  count(*) FILTER (WHERE remote_scope = 'global') global,
                  count(*) FILTER (WHERE remote_scope = 'onsite') onsite
           FROM jobs WHERE lower(regexp_replace(coalesce(company,''), '[^a-z0-9]+', '', 'g')) = %s
              OR lower(company) = lower(%s)""",
        (key, name),
    ).fetchone()
    # norm_company in SQL is approximate; also match exact display names
    job_rows = conn.execute(
        "SELECT id, company, remote_scope, location, filter_pass FROM jobs WHERE company = %s",
        (name,),
    ).fetchall()
    n_jobs = len(job_rows) or int((jobs or {}).get("n") or 0)
    best = None
    if job_rows:
        # best fit from these rows if scores exist — query again
        scored = conn.execute("SELECT max(fit_score) best FROM jobs WHERE company = %s", (name,)).fetchone()
        best = float(scored["best"]) if scored and scored["best"] is not None else None
    elif jobs and jobs["best"] is not None:
        best = float(jobs["best"])

    scopes = {}
    for j in job_rows:
        scopes[j["remote_scope"] or "unknown"] = scopes.get(j["remote_scope"] or "unknown", 0) + 1
    remote_policy = None
    if scopes:
        parts = [_remote_label(k, n) for k, n in sorted(scopes.items(), key=lambda kv: -kv[1])]
        remote_policy = "Your jobs here: " + " · ".join(parts)
    remote_policy = remote_policy or _txt(profile.get("remote_policy") or profile.get("remote"))

    contacts = []
    if fixtures_dir:
        cmap = contact_map(conn, fixtures_dir)
        seen = set()
        for j in job_rows:
            c = cmap.get(j["id"])
            if c and c.get("email") and c["email"] not in seen:
                seen.add(c["email"])
                contacts.append({"email": c["email"], "name": c.get("name"), "job_id": j["id"]})

    # Emails published on their own postings or website (never guessed).
    seen_c = {c["email"] for c in contacts}
    try:
        ids = [j["id"] for j in job_rows]
        if ids:
            for r in conn.execute("SELECT job_id, email, name, source_url, fetched_at FROM public_contacts WHERE job_id = ANY(%s) ORDER BY id", (ids,)).fetchall():
                if r["email"] not in seen_c:
                    seen_c.add(r["email"])
                    contacts.append({"email": r["email"], "name": r["name"], "job_id": r["job_id"],
                                     "source": "Listed in the job post", "source_url": r["source_url"], "checked": str(r["fetched_at"])[:10]})
    except Exception:
        pass
    he = profile.get("hiring_email") if isinstance(profile.get("hiring_email"), dict) else None
    if he and he.get("email") and he["email"] not in seen_c:
        contacts.append({"email": he["email"], "name": None, "source": "Company website", "source_url": he.get("source_url"), "checked": he.get("fetched_at")})
    for c_ in contacts:
        c_.setdefault("source", "Recruiter email to you")

    source_recs = []
    seen_u = set()
    for l in links:
        if l["url"] in seen_u:
            continue
        seen_u.add(l["url"])
        source_recs.append({"url": l["url"], "title": l["title"], "kind": l["kind"]})
    if website and website not in seen_u:
        source_recs.insert(0, {"url": website, "title": "Website", "kind": "website"})

    fetched_at = str(row["fetched_at"]) if row and row.get("fetched_at") else None

    payload = {
        "name": name,
        "display_name": (row.get("display_name") if row else None) or name,
        "company_key": key,
        "what_they_do": _txt(profile.get("what_they_do")),
        "size": _txt(profile.get("size")),
        "funding": _txt(profile.get("funding_or_public") or profile.get("funding")),
        "hq": _txt(profile.get("hq")),
        "remote_policy": remote_policy,
        "industry": _txt(profile.get("industry")),
        "employer_type": profile.get("employer_type") if profile.get("employer_type") in ("direct", "staffing", "recruiter", "unknown") else None,
        "note": _txt(profile.get("note") if profile.get("employer_type") in ("staffing", "recruiter") else None),
        "glassdoor": gd,
        "culture": culture,
        "news": news,
        "tech_stack": tech,
        "tech_stack_source": _txt(profile.get("tech_stack_source")),
        "website": website,
        "careers": careers["url"] if careers else None,
        "linkedin": linkedin["url"] if linkedin else None,
        "contacts": contacts,
        "jobs": n_jobs,
        "best_fit": best,
        "sources": source_recs,
        "fetched_at": fetched_at,
        "has_profile": bool(row),
    }

    conn.execute(
        """INSERT INTO company_enrichment (company_key, payload, sources, fetched_at)
           VALUES (%s, %s::jsonb, %s::jsonb, COALESCE(%s::timestamptz, now()))
           ON CONFLICT (company_key) DO UPDATE SET
             payload=EXCLUDED.payload, sources=EXCLUDED.sources,
             fetched_at=COALESCE(EXCLUDED.fetched_at, company_enrichment.fetched_at)""",
        (key, json.dumps(payload), json.dumps(source_recs), fetched_at),
    )
    # return with DB timestamp
    cached = conn.execute(
        "SELECT fetched_at FROM company_enrichment WHERE company_key=%s", (key,)
    ).fetchone()
    if cached and cached["fetched_at"]:
        payload["fetched_at"] = str(cached["fetched_at"])
    return payload

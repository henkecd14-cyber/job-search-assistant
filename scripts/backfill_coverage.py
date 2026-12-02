"""Fill data gaps from public pages (GET only). Never invents values.

  .venv/bin/python scripts/backfill_coverage.py dates|contacts|all

dates:    posted date from the posting's JSON-LD (datePosted) or ATS data.
          Jobs with no published date keep posted_at NULL; the UI shows "Found <first_seen>".
contacts: recruiter / hiring emails that appear verbatim on a public posting page or in the
          posting text. Stored in public_contacts with source URL + fetch date. Never guessed.
Results live in the local Postgres only.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone

import httpx

from jobassist.config import get_config
from jobassist.db import connect

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
SKIP_EMAIL = re.compile(r"(noreply|no-reply|donotreply|example\.|sentry|wixpress|@dice\.com|@user\.dice\.com|"
                        r"privacy|accommodation|accessibility|eeo|legal|\.png|\.jpg|\.webp|\.svg|u003e)", re.I)

DDL = """
CREATE TABLE IF NOT EXISTS public_contacts (
  id bigserial PRIMARY KEY,
  job_id text, company_key text, email text NOT NULL, name text,
  source_url text NOT NULL, source_kind text NOT NULL,
  fetched_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (job_id, email)
);
"""


def get(url):
    try:
        r = httpx.get(url, timeout=15, follow_redirects=True, headers={"User-Agent": UA, "Accept": "text/html"})
        return r.status_code, r.text or ""
    except Exception:
        return None, ""


def jsonld_date(html):
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip(), strict=False)
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if isinstance(it, dict) and it.get("@graph"):
                items.extend(it["@graph"])
        for it in items:
            if isinstance(it, dict) and it.get("datePosted"):
                return str(it["datePosted"])
    m = re.search(r'"datePosted"\s*:\s*"([^"]+)"', html)
    return m.group(1) if m else None


def parse_date(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
        return datetime.fromisoformat(m.group(1)).replace(tzinfo=timezone.utc) if m else None


def urls_for(row):
    raw = row["raw"] or {}
    out = [s.get("url") for s in raw.get("sightings") or [] if isinstance(s, dict) and s.get("url")]
    if row["canonical_url"]:
        out.append(row["canonical_url"])
    seen, res = set(), []
    for u in out:
        if u and u.startswith("http") and u not in seen:
            seen.add(u); res.append(u)
    return res


def dates(conn):
    rows = conn.execute("SELECT id, canonical_url, raw FROM jobs WHERE filter_pass AND posted_at IS NULL").fetchall()
    filled = 0
    for r in rows:
        for url in urls_for(r):
            status, html = get(url)
            d = parse_date(jsonld_date(html)) if html else None
            if d:
                conn.execute(
                    "UPDATE jobs SET posted_at=%s, raw = jsonb_set(coalesce(raw,'{}'::jsonb), '{posted_source}', %s::jsonb) WHERE id=%s",
                    (d, json.dumps({"url": url, "kind": "JSON-LD datePosted", "checked": datetime.now(timezone.utc).isoformat()}), r["id"]))
                filled += 1
                break
            time.sleep(0.4)
    left = conn.execute("SELECT count(*) n FROM jobs WHERE filter_pass AND posted_at IS NULL").fetchone()["n"]
    print(f"dates: checked {len(rows)}, filled {filled}, still missing {left}")


def contacts(conn):
    conn.execute(DDL)
    from jobassist.normalize import norm_company
    rows = conn.execute("SELECT id, company, canonical_url, description, raw FROM jobs WHERE filter_pass").fetchall()
    found = 0
    for r in rows:
        hits = []
        for e in EMAIL_RE.findall(r["description"] or ""):
            hits.append((e, r["canonical_url"] or "posting text", "posting text"))
        for e, url, kind in hits:
            e = e.strip(".").lower()
            if SKIP_EMAIL.search(e):
                continue
            cur = conn.execute(
                """INSERT INTO public_contacts (job_id, company_key, email, source_url, source_kind)
                   VALUES (%s,%s,%s,%s,%s) ON CONFLICT (job_id, email) DO NOTHING RETURNING id""",
                (r["id"], norm_company(r["company"] or ""), e, url, kind))
            if cur.fetchone():
                found += 1
    n = conn.execute("SELECT count(DISTINCT job_id) n FROM public_contacts").fetchone()["n"]
    print(f"contacts: {found} new public emails; jobs with a public contact: {n}")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    c = connect(get_config())
    if what in ("dates", "all"):
        dates(c)
    if what in ("contacts", "all"):
        contacts(c)


# ---------------- company enrichment ----------------
SIZE_KEYS = ("numberOfEmployees",)


def _meta(html, name):
    for pat in (rf'<meta[^>]+(?:name|property)=["\']{name}["\'][^>]+content=["\']([^"\']+)',
                rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:name|property)=["\']{name}["\']'):
        m = re.search(pat, html, re.I)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return None


def _orgs_from_ld(html):
    out = []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip(), strict=False)
        except Exception:
            continue
        for it in (data if isinstance(data, list) else [data]):
            if isinstance(it, dict) and isinstance(it.get("hiringOrganization"), dict):
                out.append(it["hiringOrganization"])
    return out


def _first_url(v):
    if isinstance(v, list):
        v = next((x for x in v if isinstance(x, str) and x.startswith("http")), None)
    return v if isinstance(v, str) and v.startswith("http") else None


BOARD_LI = re.compile(r"linkedin\.com/company/(dice|wellfound|angellist|linkedin|ycombinator|efinancialcareers)\b", re.I)


def merge_profile(conn, company, patch, new_sources):
    from jobassist.coach import get_company_profile, upsert_company_profile
    row = get_company_profile(conn, company)
    prof = dict(row["profile"] or {}) if row else {}
    if isinstance(prof, str):
        prof = json.loads(prof)
    for k, v in patch.items():
        if v and (not prof.get(k) or (k == "linkedin_url" and BOARD_LI.search(str(prof.get(k))))):
            prof[k] = v
    if BOARD_LI.search(str(prof.get("linkedin_url") or "")):
        prof.pop("linkedin_url", None)
    srcs = list(row["sources"] or []) if row else []
    have = {(s.get("url") if isinstance(s, dict) else s) for s in srcs}
    for s in new_sources:
        if s["url"] not in have:
            srcs.append(s); have.add(s["url"])
    upsert_company_profile(conn, company, prof, srcs, row["is_staffing"] if row else None)


def orgs(conn):
    today = datetime.now(timezone.utc).date().isoformat()
    rows = conn.execute("SELECT id, company, canonical_url, raw, skills FROM jobs WHERE filter_pass AND company NOT LIKE '(recruiter%%'").fetchall()
    by_co = {}
    for r in rows:
        by_co.setdefault(r["company"], []).append(r)
    done = 0
    for company, jobs in by_co.items():
        patch, srcs = {}, []
        size = next(((j["raw"] or {}).get("extra", {}).get("company_size") for j in jobs if (j["raw"] or {}).get("extra", {}).get("company_size")), None)
        if size:
            patch["size"] = f"{size} employees"
        # tech stack: skills named in their own postings
        tech = []
        for j in jobs:
            for s in j["skills"] or []:
                if s not in tech:
                    tech.append(s)
        if tech:
            patch["tech_stack"] = tech[:8]
            patch["tech_stack_source"] = "Skills named in their job posts"
        for j in jobs[:2]:
            for url in urls_for(j)[:1]:
                status, html = get(url)
                if not html:
                    continue
                for org in _orgs_from_ld(html):
                    site = _first_url(org.get("sameAs")) or _first_url(org.get("url"))
                    if site and not any(h in site for h in ("wellfound.com", "dice.com", "linkedin.com")):
                        patch.setdefault("website", site)
                    if "linkedin.com/company" in (_first_url(org.get("sameAs")) or ""):
                        patch.setdefault("linkedin_url", _first_url(org.get("sameAs")))
                    emp = org.get("numberOfEmployees")
                    if isinstance(emp, dict) and (emp.get("minValue") or emp.get("value")):
                        patch.setdefault("size", f"{emp.get('minValue') or emp.get('value')}{'–' + str(emp['maxValue']) if emp.get('maxValue') else ''} employees")
                srcs.append({"url": url, "title": "Job posting", "used_for": "company website, size", "fetched_at": today})
        site = patch.get("website")
        if site:
            status, html = get(site)
            if html and status and status < 400:
                desc = _meta(html, "description") or _meta(html, "og:description")
                if desc and len(desc) > 30:
                    patch["what_they_do"] = desc[:300]
                m = re.search(r'href=["\']([^"\']*(?:careers|jobs|join-us|work-with-us)[^"\']*)["\']', html, re.I)
                if m:
                    href = m.group(1)
                    if href.startswith("/"):
                        href = site.rstrip("/") + href
                    if href.startswith("http"):
                        patch["careers_url"] = href
                m = re.search(r'https://(?:www\.)?linkedin\.com/company/[A-Za-z0-9\-_%]+', html)
                if m:
                    patch.setdefault("linkedin_url", m.group(0))
                for e in EMAIL_RE.findall(html):
                    e = e.lower()
                    if re.match(r"(careers|jobs|recruit|talent|hiring|hr)[a-z]*@", e) and not SKIP_EMAIL.search(e):
                        patch.setdefault("hiring_email", {"email": e, "source_url": site, "fetched_at": today})
                srcs.append({"url": site, "title": f"{company} website", "used_for": "what they do, careers link", "fetched_at": today})
        if patch:
            merge_profile(conn, company, patch, srcs)
            done += 1
    print(f"orgs: updated {done} of {len(by_co)} companies")


def serp(conn, path):
    """Merge a Google SERP export (Apify google-search-scraper items) into company profiles."""
    today = datetime.now(timezone.utc).date().isoformat()
    items = json.load(open(path))
    by_co = {}
    names = [r["company"] for r in conn.execute("SELECT DISTINCT company FROM jobs WHERE filter_pass AND company NOT LIKE '(recruiter%%'").fetchall()]
    clean = {re.sub(r',?\s*(Inc\.?|LLC|L\.L\.C\.|Corp\.?|Corporation|Ltd\.?|Limited)$', '', n, flags=re.I).strip(): n for n in names}
    for it in items:
        q = (it.get("searchQuery") or {}).get("term") or ""
        m = re.match(r'"(.+?)" (glassdoor reviews|company funding news)', q)
        if not m or m.group(1) not in clean:
            continue
        by_co.setdefault(clean[m.group(1)], {})[m.group(2)] = it.get("organicResults") or []
    updated = 0
    for company, groups in by_co.items():
        patch, srcs = {}, []
        first = re.split(r"\W+", company.lower())[0]
        for r in groups.get("glassdoor reviews", []):
            url, desc, title = r.get("url") or "", r.get("description") or "", r.get("title") or ""
            if "glassdoor." in url and first in (title + url).lower() and "/Reviews/" in url:
                rating = None; n = None
                rr = r.get("richSnippet") or {}
                blob = json.dumps(rr) + " " + desc + " " + title
                mr = re.search(r"(?:Rating|rated)\D{0,12}([1-5]\.\d)", blob, re.I) or re.search(r"\b([1-5]\.\d)\s*(?:★|stars?|out of 5)", blob)
                mn = re.search(r"([\d,]+)\s+(?:employee\s+)?reviews", blob, re.I)
                rating = float(mr.group(1)) if mr else None
                n = int(mn.group(1).replace(",", "")) if mn else None
                patch["glassdoor"] = {"rating": rating, "n_reviews": n, "url": url}
                culture = re.sub(r"\s+", " ", desc).strip()
                if culture:
                    patch["culture"] = culture[:220]
                srcs.append({"url": url, "title": title or "Glassdoor", "used_for": "Glassdoor rating, culture notes", "fetched_at": today})
                break
        news, funding = [], None
        for r in groups.get("company funding news", []):
            url, desc, title = r.get("url") or "", r.get("description") or "", r.get("title") or ""
            blob = (title + " " + desc).lower()
            if first not in blob:
                continue
            if not funding and re.search(r"(raised|series [a-e]|seed round|funding round|valuation|publicly traded|nyse|nasdaq|acquired by|private equity)", blob):
                sent = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", desc).strip())
                hit = next((s for s in sent if re.search(r"(raised|series|seed|funding|valuation|nyse|nasdaq|acquired|private equity|public)", s, re.I)), None)
                if hit:
                    funding = hit[:200]
                    srcs.append({"url": url, "title": title, "used_for": "funding / stage", "fetched_at": today})
            host = re.sub(r"^www\.", "", re.sub(r"^https?://([^/]+).*", r"\1", url))
            is_news = any(k in host for k in ("news", "techcrunch", "reuters", "bloomberg", "businesswire", "prnewswire", "globenewswire", "forbes", "axios", "fortune", "venturebeat", "siliconangle", "crunchbase.com/news", "wsj", "cnbc", "fiercehealthcare", "finextra", "fintech")) or "/news" in url or "/press" in url or "/blog" in url
            if is_news and len(news) < 3 and "linkedin.com" not in host:
                news.append({"title": title, "url": url, "source": host, "date": r.get("date")})
        if funding:
            patch["funding_or_public"] = funding
        if news:
            patch["news"] = news
            for n_ in news:
                srcs.append({"url": n_["url"], "title": n_["title"], "used_for": "recent news", "fetched_at": today})
        if patch:
            merge_profile(conn, company, patch, srcs)
            updated += 1
    print(f"serp: updated {updated} of {len(by_co)} companies")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("orgs", "serp"):
    c = connect(get_config())
    if sys.argv[1] == "orgs":
        orgs(c)
    else:
        serp(c, sys.argv[2])

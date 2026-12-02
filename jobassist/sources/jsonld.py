"""schema.org JobPosting from any public job page (Dice, eFC, LinkedIn, Greenhouse...)."""
import json, re
from ..normalize import Job, clean_text


def parse_jobposting(html_text):
    for m in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html_text, re.S):
        try:
            d = json.loads(m)
        except json.JSONDecodeError:
            continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d])):
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                return x
    return None


def _loc(jp):
    locs = jp.get("jobLocation") or []
    locs = locs if isinstance(locs, list) else [locs]
    out = []
    for l in locs:
        a = (l or {}).get("address") or {}
        out.append(", ".join(x for x in [a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry") if isinstance(a.get("addressCountry"), str) else None] if x))
    return "; ".join(o for o in out if o)


def _pay(jp):
    bs = jp.get("baseSalary") or {}
    v = bs.get("value") or {}
    if isinstance(v, dict) and (v.get("minValue") or v.get("maxValue") or v.get("value")):
        unit = (v.get("unitText") or "").lower()
        lo, hi = v.get("minValue") or v.get("value"), v.get("maxValue") or v.get("value")
        return f"${lo} - ${hi} per {'hour' if 'hour' in unit else 'year'}"
    return ""


def job_from_jsonld(jp, source, source_id, url):
    org = jp.get("hiringOrganization") or {}
    remote = "Remote" if jp.get("jobLocationType") == "TELECOMMUTE" else ""
    req = jp.get("applicantLocationRequirements") or []
    req = req if isinstance(req, list) else [req]
    req_names = ", ".join((r or {}).get("name", "") for r in req)
    et = jp.get("employmentType")
    return Job(source=source, source_id=source_id, url=url, title=clean_text(jp.get("title", "")),
               company=clean_text(org.get("name", "") if isinstance(org, dict) else str(org)),
               location=_loc(jp) or req_names, description=clean_text(jp.get("description", "")),
               pay_text=_pay(jp), employment_text=" ".join(et) if isinstance(et, list) else (et or ""),
               remote_hint=" ".join(x for x in [remote, req_names] if x), posted_at=jp.get("datePosted"))

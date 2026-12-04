"""eFinancialCareers public job-search JSON (the same endpoint its site calls; GET, no key)."""
import json
from ..normalize import Job, clean_text
from .http import fetch_cached, Blocked

QUERIES = ["AI engineer", "LLM", "agentic AI", "Advent Geneva", "Addepar", "Advent APX", "portfolio accounting automation python",
           "solutions engineer", "AI architect", "senior software engineer python", "fund operations", "investment operations"]
API = "https://job-search-api.efinancialcareers.com/v1/efc/jobs/search"


def fetch(cfg, queries=QUERIES, page_size=30):
    jobs, notes = [], []
    for q in queries:
        url = f"{API}?q={q.replace(' ', '%20')}&countryCode2=US&page=1&pageSize={page_size}"
        try:
            body, how = fetch_cached(cfg, "efc", q, url, "json")
        except Blocked as e:
            notes.append(f"efc '{q}': {e}")
            continue
        data = json.loads(body).get("data", [])
        for d in data:
            loc = (d.get("jobLocation") or {}).get("displayName", "")
            pay = d.get("salary") or ""
            lo_, hi_ = float(d.get("minSalary") or 0), float(d.get("maxSalary") or 0)
            if lo_ > 0 or hi_ > 0:
                pay += f" ${d.get('minSalary') or d.get('maxSalary')} - ${d.get('maxSalary') or d.get('minSalary')} per {'hour' if 'HOUR' in str(d.get('jobPaymentType')).upper() else 'year'}"
            jobs.append(Job(source="efc", source_id=d["id"], url="https://www.efinancialcareers.com" + d.get("detailsPageUrl", ""),
                            title=d.get("title", ""), company=d.get("companyName", ""), location=loc,
                            description=clean_text(d.get("description") or d.get("summary") or ""), pay_text=pay,
                            employment_text=d.get("employmentType") or "", remote_hint=f"{d.get('workArrangementType') or ''} {loc}",
                            posted_at=d.get("postedDate"), extra={"query": q}))
        notes.append(f"efc '{q}': {len(data)} ({how})")
    return jobs, notes

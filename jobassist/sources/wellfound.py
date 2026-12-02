"""Wellfound role pages (public search results, Apollo state in __NEXT_DATA__). Listing-level data only
(title, compensation, remote locations, company pitch); open the link for the full description."""
import json, re
from ..normalize import Job, clean_text
from .http import fetch_cached, Blocked

PAGES = ["role/r/ai-engineer", "role/r/machine-learning-engineer", "role/r/data-engineer"]


def parse(html_text):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html_text, re.S)
    if not m:
        return []
    data = json.loads(m.group(1))
    state = data.get("props", {}).get("pageProps", {}).get("apolloState", {}).get("data") or {}
    if not state:   # search any dict that looks like an apollo cache
        def find(o):
            if isinstance(o, dict):
                if any(k.startswith("JobListingSearchResult:") for k in o):
                    return o
                for v in o.values():
                    r = find(v)
                    if r:
                        return r
            return None
        state = find(data) or {}
    out = []
    for k, st in state.items():
        if not k.startswith("StartupResult:"):
            continue
        for ref in st.get("highlightedJobListings") or []:
            jl = state.get(ref.get("__ref", ""))
            if not jl:
                continue
            locs = jl.get("acceptedRemoteLocationNames") or jl.get("locationNames") or []
            out.append(Job(source="wellfound", source_id=str(jl["id"]),
                           url=f"https://wellfound.com/jobs/{jl['id']}-{jl.get('slug', '')}",
                           title=jl.get("title", ""), company=st.get("name", ""), location=", ".join(locs),
                           description=clean_text((st.get("highConcept") or "") + "\nRole: " + (jl.get("primaryRoleTitle") or "")),
                           pay_text=jl.get("compensation") or "", employment_text=jl.get("jobType") or "",
                           remote_hint=("Remote " if jl.get("remote") else "") + ", ".join(locs),
                           extra={"company_size": st.get("companySize"), "listing_only": True}))
    return out


def fetch(cfg, pages=PAGES):
    jobs, notes = [], []
    for p in pages:
        try:
            body, how = fetch_cached(cfg, "wellfound", p, f"https://wellfound.com/{p}", "html", host_delay=3)
        except Blocked as e:
            notes.append(f"wellfound {p}: {e}")
            continue
        got = parse(body)
        notes.append(f"wellfound {p}: {len(got)} listings ({how})")
        jobs += got
    return jobs, notes

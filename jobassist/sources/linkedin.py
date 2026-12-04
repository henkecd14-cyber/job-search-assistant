"""LinkedIn public (guest) job search cards. Often rate-limited (429) from servers; then the last
snapshot under fixtures/linkedin/ is used and the run notes say so. No login, no scraping behind auth."""
import html, re
from ..normalize import Job, clean_text
from .http import fetch_cached, Blocked

QUERIES = ["agentic ai engineer", "forward deployed engineer", "ai solutions architect", "AI Automation Engineer", "Advent Geneva",
           "solutions engineer AI", "AI architect", "senior software engineer python", "fund operations"]


def parse(html_text):
    out = []
    for card in html_text.split('data-entity-urn="urn:li:jobPosting:')[1:]:
        jid = card.split('"', 1)[0]
        g = lambda cls: (lambda m: clean_text(m.group(1)) if m else "")(re.search(r'class="[^"]*' + cls + r'[^"]*"[^>]*>(.*?)</(?:h3|h4|span|a|time)>', card, re.S))
        title = g("base-search-card__title")
        company = clean_text(re.sub(r"<[^>]+>", " ", (re.search(r'base-search-card__subtitle">(.*?)</h4>', card, re.S) or [None, ""])[1]))
        loc = g("job-search-card__location")
        pay = g("job-search-card__salary-info")
        posted = re.search(r'datetime="([\d-]+)"', card)
        if title:
            out.append(Job(source="linkedin", source_id=jid, url=f"https://www.linkedin.com/jobs/view/{jid}", title=title,
                           company=company, location=loc, pay_text=pay, remote_hint=loc,
                           posted_at=posted.group(1) if posted else None, extra={"listing_only": True}))
    return out


def fetch(cfg, queries=QUERIES):
    jobs, notes = [], []
    for q in queries:
        url = ("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=" + q.replace(" ", "%20")
               + "&location=United%20States&f_WT=2&f_TPR=r604800&start=0")
        try:
            body, how = fetch_cached(cfg, "linkedin", q, url, "html", host_delay=4, retries=1)
        except Blocked as e:
            notes.append(f"linkedin '{q}': {e} (no snapshot yet)")
            continue
        got = parse(body)
        for j in got:   # the search used LinkedIn's Remote filter (f_WT=2); card location is the company's base
            j.remote_hint = f"Remote (LinkedIn remote filter); base {j.location}"
            j.extra["query"] = q
        notes.append(f"linkedin '{q}': {len(got)} cards ({how})")
        jobs += got
    return jobs, notes

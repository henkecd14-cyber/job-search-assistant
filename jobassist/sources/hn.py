"""Hacker News monthly 'Ask HN: Who is hiring?' via the public Algolia HN API (no key)."""
import json, re
from ..normalize import Job, clean_text
from .http import fetch_cached, Blocked

ROLE_WORDS = re.compile(r"engineer|developer|scientist|architect|lead|manager|designer|analyst|researcher|founding|swe|sre|devops|head of|cto", re.I)


def latest_thread(cfg):
    body, how = fetch_cached(cfg, "hn", "who_is_hiring_index",
                             "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=6", "json")
    hits = [h for h in json.loads(body)["hits"] if h["title"].startswith("Ask HN: Who is hiring?")]
    return hits[0] if hits else None


def parse_comment(c):
    text = clean_text(c.get("text") or "")
    if not text or len(text) < 60:
        return None
    first = text.split("\n")[0]
    segs = [s.strip() for s in re.split(r"\s\|\s|\s•\s|\s—\s", first) if s.strip()]
    company = re.sub(r"\(.*?\)", "", segs[0]).strip() if segs else ""
    roles = [s for s in segs[1:] if ROLE_WORDS.search(s) and len(s) < 160]
    nonloc = [s for s in segs[1:] if not re.search(r"^(remote|onsite|on-site|hybrid|full[- ]?time|part[- ]?time|contract)\b", s, re.I) and not re.search(r"\$|https?://", s)]
    title = "; ".join(roles[:3]) if roles else (nonloc[0] if nonloc else "Multiple roles")
    loc = next((s for s in segs[1:] if re.search(r"remote|onsite|on-site|hybrid|\b[A-Z][a-z]+,?\s?(?:[A-Z]{2}|CA|NY)\b|sf|nyc|london", s, re.I) and s not in roles), "")
    pay = next((s for s in segs if re.search(r"\$|\d+k\b|€|£", s)), "")
    return Job(source="hn", source_id=str(c["id"]), url=f"https://news.ycombinator.com/item?id={c['id']}",
               title=title, company=company[:80], location=loc[:120], description=text[:12000],
               pay_text=pay + " " + text[:3000], employment_text=first + " " + text[:600], remote_hint=first,
               posted_at=c.get("created_at"), extra={"hn_author": c.get("author"), "first_line": first[:300]})


def fetch(cfg):
    notes = []
    try:
        story = latest_thread(cfg)
    except Blocked as e:
        return [], [f"hn index: {e}"]
    if not story:
        return [], ["hn: no 'Who is hiring?' thread found"]
    sid = story["objectID"]
    body, how = fetch_cached(cfg, "hn", f"item_{sid}", f"https://hn.algolia.com/api/v1/items/{sid}", "json", timeout=60)
    item = json.loads(body)
    jobs = [j for j in (parse_comment(c) for c in item.get("children", [])) if j]
    for j in jobs:
        j.extra["thread"] = story["title"]
    notes.append(f"hn: '{story['title']}' {len(item.get('children', []))} top-level comments -> {len(jobs)} posts ({how})")
    return jobs, notes

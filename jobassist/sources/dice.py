"""Dice: (1) alert/recruiter mail exported from Gmail (read-only) into fixtures/dice_gmail/*.json,
(2) public Dice search pages for her alert queries, (3) public job-detail pages (JSON-LD) to enrich both."""
import glob, html, json, os, re
from ..normalize import Job, clean_text
from .http import fetch_cached, Blocked
from .jsonld import parse_jobposting, job_from_jsonld

DETAIL = re.compile(r"https?://(?:www\.)?dice\.com/job-detail/([0-9a-f-]{36})", re.I)
# Her Dice alerts: track A (AI engineering) and track B (Geneva/APX/Addepar + automation)
QUERIES = ["AI Engineer LLM", "Agentic AI Engineer", "Forward Deployed Engineer AI", "LangGraph",
           "AI Automation Engineer", "Advent Geneva", "Addepar", "Advent APX",
           # widened Dec 4 to her real targets
           "Solutions Engineer AI", "Solutions Architect AI", "AI Architect", "Senior Software Engineer Python",
           "Senior AI Engineer", "Fund Operations", "Investment Operations Python"]


def detail(cfg, uuid):
    """Fetch + parse one public Dice job page. Returns Job or None (expired listings 404/410)."""
    url = f"https://www.dice.com/job-detail/{uuid}"
    try:
        body, how = fetch_cached(cfg, "dice_detail", uuid, url, "html", host_delay=1.2, max_age_h=72)
    except Blocked:
        return None
    jp = parse_jobposting(body)
    if not jp:
        return None
    j = job_from_jsonld(jp, "dice", uuid, url)
    j.extra["fetched"] = how
    return j


# ---------------- Gmail exports ----------------
def _digest_jobs(body):
    """Dice digest/profile-match mail: blocks of Title <job-detail url> Company Location Posted."""
    out = []
    parts = DETAIL.split(body)
    # parts: [pre, uuid1, after1, uuid2, after2...]; title is the last non-empty line before the link
    for i in range(1, len(parts), 2):
        pre, uuid, after = parts[i - 1], parts[i], parts[i + 1] if i + 1 < len(parts) else ""
        pre_lines = [l.strip(" <>\t") for l in pre.strip().splitlines() if l.strip(" <>\t")]
        title = pre_lines[-1] if pre_lines else ""
        after_lines = [l.strip(" <>\t") for l in after.splitlines() if l.strip(" <>\t") and not l.strip().startswith("<http")]
        company = after_lines[0] if after_lines else ""
        location = after_lines[1] if len(after_lines) > 1 and not after_lines[1].startswith("Posted") else ""
        if company.startswith(("View All", "Posted")) or len(company) > 60 or re.search(r"jobs found|here are", company, re.I):
            company, location = "", ""
        if location and not re.search(r"remote|usa|,|united states", location, re.I):
            location = ""
        out.append((uuid.lower(), title, company, location))
    return out


def _recruiter_job(msg):
    body = clean_text(msg.get("body", ""))
    subj = msg.get("subject", "")
    role = re.search(r"(?:Role|Position|Job Title)\s*:\s*([^\n]+)", body)
    loc = re.search(r"Location\s*:\s*([^\n]+)", body)
    mode = re.search(r"(?:Hiring Mode|Duration|Job Type|Employment Type)\s*:\s*([^\n]+)", body)
    title = (role.group(1) if role else re.split(r"\|\||\s\|\s", re.sub(r"^(re|fwd?):\s*", "", subj, flags=re.I))[0]).strip(" :-")
    if role is None:   # "Fulltime Permanent Opportunity || FDE Engineer || Madison, WI (Remote)"
        bits = [b.strip() for b in re.split(r"\|\||\s\|\s", re.sub(r"^(re|fwd?):\s*", "", subj, flags=re.I)) if b.strip()]
        title = next((b for b in bits if re.search(r"engineer|architect|analyst|developer|officer|clerk|manager|scientist", b, re.I)), bits[0] if bits else subj)
    sender = re.sub(r"\s*<.*", "", msg.get("from", ""))
    company = ""
    m = re.search(r"Greetings from ([^,\n]+)", body) or re.search(r"\n([A-Z][\w&.\- ]+(?:Inc|LLC|Corp|Technologies|Solutions)\.?)\n", body)
    if m:
        company = m.group(1).strip(" .,")
    return Job(source="dice_gmail", source_id=msg["id"], url=f"https://mail.google.com/mail/u/0/#all/{msg['id']}",
               title=clean_text(title), company=company or f"(recruiter: {sender})",
               location=(loc.group(1).strip() if loc else (subj.split("||")[-1].strip() if "||" in subj else "")),
               description=body[:12000], pay_text=body[:12000], employment_text=(mode.group(1) if mode else "") + " " + subj,
               remote_hint=subj, posted_at=msg.get("date"), extra={"kind": "recruiter_email", "subject": subj})


def from_gmail_exports(cfg, enrich=True):
    jobs, notes = [], []
    for p in sorted(glob.glob(os.path.join(cfg.fixtures_dir, "dice_gmail", "*.json"))):
        msg = json.load(open(p))
        frm, subj = msg.get("from", ""), msg.get("subject", "")
        if "connect.dice.com" in frm:
            links = _digest_jobs(msg.get("body", ""))
            if not links:
                notes.append(f"{msg['id']}: no job links ({subj[:50]})")
            for uuid, title, company, location in links:
                j = detail(cfg, uuid) if enrich else None
                if j is None:
                    j = Job(source="dice", source_id=uuid, url=f"https://www.dice.com/job-detail/{uuid}", title=clean_text(title),
                            company=clean_text(company), location=clean_text(location), remote_hint=location,
                            extra={"expired_or_unfetched": True})
                j.extra.update({"via": "gmail_alert", "email_id": msg["id"], "email_subject": subj})
                j.extra["sent_to_me"] = True
                jobs.append(j)
        elif re.search(r"@(user|recruiter)\.dice\.com", frm):
            j = _recruiter_job(msg)
            j.extra["sent_to_me"] = True
            # a recruiter mail may include a Dice link to the posting -> same job, dedupe merges it
            m = DETAIL.search(msg.get("body", ""))
            if m:
                j.extra["dice_uuid"] = m.group(1).lower()
            jobs.append(j)
    return jobs, notes


# ---------------- public search ----------------
def _cards(html_text):
    out = []
    for chunk in html_text.split('data-testid="job-search-job-card-link"')[1:]:
        m = re.search(r'href="/job-detail/([0-9a-f-]{36})"', chunk)
        if not m:
            continue
        body = chunk[chunk.find(">") + 1:6000]          # drop the rest of the opening <a ...> tag
        body = body.split('data-testid="job-search-job-card-link"')[0]
        t = re.sub(r"<[^>]+>", " | ", body)
        t = [x.strip() for x in html.unescape(re.sub(r"(\s*\|\s*)+", " | ", t)).split(" | ") if x.strip() and x.strip() != "•"]
        # t: [ '>', title, company, location, posted, employment, pay? ...]
        t = [x for x in t if x not in (">", "\"", "/a") and not x.startswith("<") and x not in ("Easy Apply",)]
        out.append({"uuid": m.group(1), "fields": t[:8]})
    return out


def search(cfg, queries=QUERIES, per_query=12, detail_limit=120):
    jobs, notes, seen = [], [], set()
    for q in queries:
        url = "https://www.dice.com/jobs?q=" + q.replace(" ", "%20") + "&filters.workplaceTypes=Remote&countryCode=US&pageSize=20"
        try:
            body, how = fetch_cached(cfg, "dice_search", q, url, "html")
        except Blocked as e:
            notes.append(f"dice search '{q}': {e}")
            continue
        cards = _cards(body)[:per_query]
        notes.append(f"dice search '{q}': {len(cards)} cards ({how})")
        for c in cards:
            if c["uuid"] in seen:
                continue
            seen.add(c["uuid"])
            j = detail(cfg, c["uuid"]) if len(seen) <= detail_limit else None
            f = c["fields"]
            if j is None:
                j = Job(source="dice", source_id=c["uuid"], url=f"https://www.dice.com/job-detail/{c['uuid']}",
                        title=f[0] if f else "", company=f[1] if len(f) > 1 else "", location=f[2] if len(f) > 2 else "",
                        pay_text=" ".join(f[3:]), employment_text=" ".join(f[3:]), remote_hint=" ".join(f[2:3]))
            else:
                j.pay_text = j.pay_text or " ".join(f[3:])
                j.employment_text = j.employment_text + " " + " ".join(f[3:])
                j.remote_hint = (j.remote_hint + " " + (f[2] if len(f) > 2 else "")).strip()
            j.extra["query"] = q
            jobs.append(j)
    return jobs, notes

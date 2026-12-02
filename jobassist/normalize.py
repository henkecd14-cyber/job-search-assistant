"""Turn raw source records into one normalized job shape: text cleanup, pay, remote scope, employment."""
import hashlib, html, re
from dataclasses import dataclass, field, asdict
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

PHONE = re.compile(r"(?<!\d)(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")


@dataclass
class Job:
    source: str                 # dice_gmail | dice | hn | wellfound | linkedin | efc | url
    source_id: str
    url: str
    title: str
    company: str = ""
    location: str = ""
    description: str = ""
    pay_text: str = ""
    employment_text: str = ""
    remote_hint: str = ""       # free text from the source ("Remote", "remote: true", "Hybrid")
    posted_at: str | None = None
    extra: dict = field(default_factory=dict)

    def as_dict(self):
        return asdict(self)


def clean_text(s):
    s = html.unescape(s or "")
    s = re.sub(r"<(br|/p|/li|/div|/h\d)\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "\n• ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("\u200c", " ").replace("\xa0", " ")
    s = PHONE.sub("[phone removed]", s)          # hard rule: no phone numbers stored anywhere
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


# ---------------- URL canonicalization (dedupe step 1) ----------------
_TRACKING = re.compile(r"^(utm_|ref|refId|trk|trackingId|src|source|gh_src|lever-|eid|position|pageNum|searchId)", re.I)


def canonical_url(url):
    if not url:
        return ""
    u = urlsplit(url.strip())
    host = u.netloc.lower().removeprefix("www.")
    path = u.path.rstrip("/")
    if host == "mail.google.com":                      # one email = one record; id lives in the fragment
        return "gmail:" + u.fragment.split("/")[-1]
    m = re.search(r"/job-detail/([0-9a-f-]{36})", path, re.I)
    if "dice.com" in host and m:
        return f"https://dice.com/job-detail/{m.group(1).lower()}"
    m = re.search(r"/jobs/view/(?:[^/]*-)?(\d{6,})", path)
    if "linkedin.com" in host and m:
        return f"https://linkedin.com/jobs/view/{m.group(1)}"
    m = re.search(r"/jobs/(\d+)", path)
    if "wellfound.com" in host and m:
        return f"https://wellfound.com/jobs/{m.group(1)}"
    m = re.search(r"\.id(\d+)", path)
    if "efinancialcareers" in host and m:
        return f"https://efinancialcareers.com/jobs/id{m.group(1)}"
    q = [(k, v) for k, v in parse_qsl(u.query) if not _TRACKING.match(k)]
    if "ycombinator.com" in host:
        q = [(k, v) for k, v in parse_qsl(u.query) if k == "id"]
    return urlunsplit(("https", host, path, urlencode(q), ""))


# ---------------- dedupe key (dedupe step 2) ----------------
_CO_SUFFIX = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|company|incorporated|plc|group|technologies|technology|solutions|systems)\b\.?", re.I)
_TITLE_NOISE = re.compile(r"\b(sr|senior|jr|junior|lead|staff|principal|i{1,3}|iv|remote|hybrid|contract|full[- ]?time|w2|c2c|us|usa)\b", re.I)


def norm_company(c):
    c = _CO_SUFFIX.sub(" ", (c or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", c).strip()


def norm_title(t):
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", (t or "").lower())
    t = re.split(r"\s[|@]\s|\|\|", t)[0]          # keep "- Team/Specialty" suffixes: they distinguish roles
    t = t.replace("a.i.", "ai").replace("artificial intelligence", "ai").replace("gen ai", "genai")
    t = _TITLE_NOISE.sub(" ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def dedupe_key(company, title):
    return f"{norm_company(company)}|{norm_title(title)}"


# ---------------- pay ----------------
_NUM = r"(?<![\d.,])\$?\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s?([kK])?"
_RANGE = re.compile(_NUM + r"\s*(?:-|–|—|to|\s(?=\s*\$))\s*" + _NUM + r"\s*(?:/|per|an?)?\s*(hour|hr|h|year|yr|annum|annually|k)?", re.I)
_SINGLE = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?([kK])?\s*(?:/|per|an?)?\s*(hour|hr|year|yr|annum)?", re.I)


def _num(v, k):
    x = float(v.replace(",", ""))
    return x * 1000 if k else x


def parse_pay(text):
    """Return (min, max, unit) with unit in {year, hour} or (None, None, None)."""
    t = (text or "").replace("USD", "$")
    for m in _RANGE.finditer(t):
        lo, hi = _num(m.group(1), m.group(2)), _num(m.group(3), m.group(4) or m.group(2))
        unit = (m.group(5) or "").lower()
        if m.group(2) and not m.group(4):           # "$90k-110" style -> both k
            hi = hi * 1000 if hi < 1000 else hi
        if m.group(4) and not m.group(2) and lo < 1000 <= hi:   # "$170-175k" style
            lo *= 1000
        if lo > hi:
            continue
        if unit in ("hour", "hr", "h") or (hi < 400 and lo >= 15):
            if hi < 400:
                return lo, hi, "hour"
        if hi >= 20000 and hi < 2_000_000:
            return lo, hi, "year"
    for m in _SINGLE.finditer(t):
        v = _num(m.group(1), m.group(2))
        unit = (m.group(3) or "").lower()
        if unit in ("hour", "hr") or 15 <= v < 400:
            if v < 400:
                return v, v, "hour"
        if 20000 <= v < 2_000_000:
            return v, v, "year"
    return None, None, None


def annualize(lo, hi, unit):
    if hi is None:
        return None
    return float(hi) * 2080 if unit == "hour" else float(hi)


# ---------------- remote scope ----------------
_NON_US = re.compile(r"\b(uk|united kingdom|london|europe|emea|eu only|germany|berlin|france|paris|spain|india|bangalore|bengaluru|hyderabad|canada only|toronto|singapore|australia|switzerland|zurich|netherlands|amsterdam|poland|brazil|latam|apac|israel|tel aviv|ireland|dublin|mexico)\b", re.I)
_STATES = "AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY"
_US = re.compile(r"\b(?:us|usa|u\.s\.|united states|us[- ]based|us only|americas|north america|est|pst|cst|mst|eastern time|pacific time)\b|\b[A-Z][a-z]+,\s?(?:" + _STATES + r")\b", re.I)
_REMOTE = re.compile(r"\bremote\b|work from home|wfh|distributed|anywhere", re.I)
_ONSITE = re.compile(r"\b(on-?site|onsite|in[- ]office|hybrid)\b", re.I)


def remote_scope(location, remote_hint, description):
    loc = f"{location} {remote_hint}"
    head = description[:1500]
    remote = bool(_REMOTE.search(loc) or _REMOTE.search(head))
    hybrid_only = bool(_ONSITE.search(loc)) and not _REMOTE.search(loc)
    if hybrid_only:
        return "onsite"
    if not remote:
        return "onsite" if _ONSITE.search(head) else "unknown"
    if _NON_US.search(loc) and not _US.search(loc):
        return "non_us"
    if re.search(r"\b(global|worldwide|anywhere)\b", loc, re.I) and not _US.search(loc):
        return "global"
    return "us"


def employment(text):
    t = (text or "").lower()
    if re.search(r"part[- ]time", t):
        return "part_time"
    if re.search(r"\bcontract|\bc2c\b|\bw-?2\b|\b1099\b|contract[- ]to[- ]hire", t):
        return "contract"
    if re.search(r"full[- ]?time|permanent|\bfte\b", t):
        return "full_time"
    return "unknown"


def job_fingerprint(*parts):
    return hashlib.sha1("|".join(p or "" for p in parts).encode()).hexdigest()[:16]

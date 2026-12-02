"""Known recruiter/hiring contacts from stored recruiter mail. Never invented, never sent."""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache

# Platform / bulk senders — not a hiring contact.
_SKIP_LOCAL = re.compile(r"^(no-?reply|do-?not-?reply|donotreply|mailer-daemon|notifications|newsletter|bounce)(\+.*)?$", re.I)
_SKIP_DOMAIN = {"connect.dice.com", "mailer.dice.com"}
_FROM_RE = re.compile(r'^\s*(?:"?([^"<]*?)"?\s*)?<([^<>@\s]+@[^<>@\s]+)>\s*$')
_BARE_EMAIL = re.compile(r"^[^<>@\s]+@[^<>@\s]+\.[^<>@\s]+$")
_HTTP = re.compile(r"^https?://", re.I)


def parse_from_header(raw: str | None) -> dict | None:
    """Parse a From header into {email, name} or None. Drops platform senders."""
    if not raw or not str(raw).strip():
        return None
    s = " ".join(str(raw).split())
    m = _FROM_RE.match(s)
    if m:
        name, email = (m.group(1) or "").strip(" \t\""), m.group(2).strip().lower()
    elif _BARE_EMAIL.match(s.strip("<> ")):
        name, email = "", s.strip("<> ").lower()
    else:
        # "Name email@host" without brackets
        m2 = re.search(r"([A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})", s, re.I)
        if not m2:
            return None
        email = m2.group(1).lower()
        name = s[:m2.start()].strip(" \t\"<>")
    if "@" not in email:
        return None
    local, _, domain = email.partition("@")
    if domain in _SKIP_DOMAIN or _SKIP_LOCAL.match(local):
        return None
    if email.startswith("dice@") and domain.endswith("dice.com"):
        return None
    return {"email": email, "name": name or None}


def posting_url(url: str | None) -> str | None:
    """Real http(s) application/posting URL. Not a gmail: id or Gmail thread."""
    if not url:
        return None
    u = str(url).strip()
    if not _HTTP.match(u):
        return None
    try:
        from urllib.parse import urlsplit
        parts = urlsplit(u)
    except Exception:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    host = parts.netloc.split("@")[-1].split(":")[0].lower()
    if host == "mail.google.com" or host.endswith(".mail.google.com"):
        return None
    return u


@lru_cache(maxsize=1)
def _fixture_contacts(fixtures_dir: str) -> dict[str, dict]:
    """Map exported Gmail message id -> {email, name} for real people only."""
    out: dict[str, dict] = {}
    folder = os.path.join(fixtures_dir, "dice_gmail")
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        path = os.path.join(folder, name)
        try:
            msg = json.loads(open(path).read())
        except Exception:
            continue
        mid = str(msg.get("id") or name[:-5])
        parsed = parse_from_header(msg.get("from"))
        if parsed:
            out[mid] = parsed
    return out


def contact_map(conn, fixtures_dir: str) -> dict[str, dict]:
    """job_id -> {email, name} from recruiter-mail sightings only. No description scraping."""
    by_msg = _fixture_contacts(fixtures_dir)
    if not by_msg:
        return {}
    rows = conn.execute("""
        SELECT job_id, source_id
        FROM job_sightings
        WHERE source = 'dice_gmail'
        ORDER BY seen_at
    """).fetchall()
    out: dict[str, dict] = {}
    for r in rows:
        contact = by_msg.get(r["source_id"])
        if contact:
            out[r["job_id"]] = contact
    return out

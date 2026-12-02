"""Contact log: manual events plus read-only sent-mail detection.

Never sends mail. Auto-detect only matches a sent message to a job when
the recipient is a known contact for that job, or the recipient domain
matches that job's stored company website. Company-only events are kept
for the log but do not light up unrelated jobs at the same employer.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from psycopg.types.json import Json

from .normalize import norm_company
from .contacts import parse_from_header
from .owner import owner_emails

CHANNELS = ("Email", "LinkedIn", "Applied", "Call")
TZ = ZoneInfo("America/New_York")
SELF_DOMAINS = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com",
    "live.com", "yahoo.com", "icloud.com", "me.com",
}
# Personal / non-job accounts we must never treat as outreach.
def _skip_addrs() -> set[str]:
    """Owner addresses plus clearly personal inboxes that are never job outreach."""
    return set(owner_emails())

DDL = """
CREATE TABLE IF NOT EXISTS contact_events (
    id              BIGSERIAL PRIMARY KEY,
    job_id          TEXT,
    company         TEXT,
    company_key     TEXT,
    occurred_at     TIMESTAMPTZ NOT NULL,
    channel         TEXT NOT NULL,
    note            TEXT NOT NULL DEFAULT '',
    source          TEXT NOT NULL DEFAULT 'manual',
    external_id     TEXT,
    to_email        TEXT,
    subject         TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, external_id)
);
ALTER TABLE contact_events ADD COLUMN IF NOT EXISTS link TEXT;
CREATE INDEX IF NOT EXISTS contact_events_job_idx
    ON contact_events (job_id, occurred_at DESC)
    WHERE job_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS contact_events_co_idx
    ON contact_events (company_key, occurred_at DESC)
    WHERE company_key IS NOT NULL;
"""


def ensure_contact_events(conn) -> None:
    conn.execute(DDL)
    conn.commit()


def _email(raw: str) -> str:
    parsed = parse_from_header(raw or "") or {}
    email = parsed.get("email") if isinstance(parsed, dict) else ""
    if not email and "@" in (raw or ""):
        m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", raw)
        email = m.group(0) if m else ""
    return (email or "").strip().lower()


def _domain(email: str) -> str:
    if "@" not in (email or ""):
        return ""
    return email.rsplit("@", 1)[-1].lower()


def _website_host(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urlparse(raw).hostname or "").lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _parse_dt(raw: str) -> datetime | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def format_contact_date(dt: datetime | None) -> str:
    if not dt:
        return ""
    local = dt.astimezone(TZ)
    return local.strftime("%b %-d")


def format_contact_label(dt: datetime | None, channel: str) -> str:
    ch = channel if channel in CHANNELS else (channel or "Email")
    d = format_contact_date(dt)
    if d:
        return f"Yes · {d} · {ch}"
    return f"Yes · {ch}"


def load_sent_mail(fixtures_dir: Path) -> list[dict[str, Any]]:
    folder = Path(fixtures_dir) / "sent_mail"
    if not folder.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except Exception:
            continue
        if isinstance(data, list):
            out.extend(x for x in data if isinstance(x, dict))
        elif isinstance(data, dict):
            out.append(data)
    return out


def _skip_addr(email: str) -> bool:
    e = (email or "").lower()
    if not e or e in _skip_addrs():
        return True
    # Generic webmail and other inboxes are allowed through; matching
    # later requires a known contact or company website domain.
    return False


def _recipient_emails(msg: dict[str, Any]) -> list[str]:
    raw = msg.get("to") or []
    if isinstance(raw, str):
        raw = [raw]
    emails = []
    for item in raw:
        e = _email(str(item))
        if e and e not in emails:
            emails.append(e)
    return emails


def _job_maps(conn) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    by_email: dict[str, list[dict]] = {}
    by_host: dict[str, list[dict]] = {}
    rows = conn.execute(
        """
        SELECT j.id, j.company, j.title, j.canonical_url AS url
        FROM jobs j
        """
    ).fetchall()
    profiles = {
        r["company_key"]: r["profile"]
        for r in conn.execute("SELECT company_key, profile FROM company_profiles").fetchall()
    }
    # contact emails from applications payload? from earlier contact_map
    from .contacts import contact_map, posting_url
    from .config import get_config
    cfg = get_config()
    cmap = contact_map(conn, str(cfg.fixtures_dir))
    for r in rows:
        rec = dict(r)
        prof = profiles.get(norm_company(rec.get("company") or "")) or {}
        if isinstance(prof, str):
            try:
                prof = json.loads(prof)
            except Exception:
                prof = {}
        rec["website"] = (prof or {}).get("website") or ""
        rec["apply_url"] = posting_url(rec.get("url") or "")
        info = cmap.get(rec["id"]) or {}
        rec["contact_email"] = (info.get("email") or "").lower()
        if rec["contact_email"]:
            by_email.setdefault(rec["contact_email"], []).append(rec)
        host = _website_host(rec["website"])
        if host and host not in SELF_DOMAINS:
            by_host.setdefault(host, []).append(rec)
        # Company-name token as a domain label (e.g. "Acme Software" ->
        # acmesoft*). Used only when the recipient domain starts with it.
        tok = _name_token(rec.get("company") or "")
        if tok:
            by_host.setdefault("~" + tok, []).append(rec)
    return by_email, by_host


_STOP = {"the", "inc", "llc", "ltd", "corp", "corporation", "co", "company", "group",
         "solutions", "technologies", "technology", "systems", "services", "consulting",
         "global", "software", "labs", "ai", "data", "usa", "us", "international"}


def _name_token(company: str) -> str:
    """First distinctive name word plus the next word ("acme|software")."""
    words = [w for w in re.split(r"[^a-z0-9]+", (company or "").lower()) if w]
    first = [w for w in words if w not in _STOP]
    if not first or len(first[0]) < 4:
        return ""
    i = words.index(first[0])
    nxt = words[i + 1] if i + 1 < len(words) else ""
    return f"{first[0]}|{nxt}"


def _label_matches(label: str, token: str) -> bool:
    """Domain label is the name word, optionally followed by a prefix of the next word.

    acmesoft ~ "Acme Software"; northstaritinc !~ "Northstar Airlines".
    """
    head, _, nxt = token.partition("|")
    if not label.startswith(head):
        return False
    rest = label[len(head):]
    return rest == "" or (len(rest) >= 3 and bool(nxt) and nxt.startswith(rest))


def match_sent_message(
    msg: dict[str, Any],
    by_email: dict[str, list[dict]],
    by_host: dict[str, list[dict]],
) -> list[dict[str, Any]]:
    """Return zero or more event dicts for a sent envelope. Never invent."""
    dt = _parse_dt(str(msg.get("date") or msg.get("sentDateTime") or ""))
    if not dt:
        return []
    tos = [e for e in _recipient_emails(msg) if e not in _skip_addrs()]
    if not tos:
        return []
    subj = (msg.get("subject") or "").strip()
    source = (msg.get("source") or "email").lower()
    if source not in ("gmail", "outlook", "email", "fixture"):
        source = "email"
    ext = str(msg.get("id") or "").strip()
    if not ext:
        return []
    link = (msg.get("link") or "").strip() or None

    matches: list[dict[str, Any]] = []
    seen_jobs: set[str] = set()
    for to in tos:
        # Known recruiter/hiring contact on a specific job — strong match.
        for job in by_email.get(to, []):
            if job["id"] in seen_jobs:
                continue
            seen_jobs.add(job["id"])
            matches.append({
                "job_id": job["id"],
                "company": job["company"],
                "company_key": norm_company(job["company"]),
                "occurred_at": dt,
                "channel": "Email",
                "note": "",
                "source": source,
                "external_id": ext,
                "to_email": to,
                "subject": subj,
                "link": link,
            })
        # Company website domain equals the recipient domain — only if
        # exactly one job at that host, or the subject mentions the title.
        host = _domain(to)
        if host in SELF_DOMAINS or host.endswith(".dice.com") or host == "dice.com":
            continue
        candidates = by_host.get(host) or []
        if not candidates:
            label = host.split(".")[0]
            for key, jobs in by_host.items():
                if key.startswith("~") and _label_matches(label, key[1:]):
                    candidates = jobs
                    break
        if not candidates:
            continue
        picked = []
        for job in candidates:
            if job["id"] in seen_jobs:
                continue
            title = (job.get("title") or "").strip()
            if len(candidates) == 1 or (title and title.lower() in subj.lower()):
                picked.append(job)
        # If several jobs share a website and the subject doesn't name one,
        # store a company-level event once, not a guess at which posting.
        if not picked and candidates and not any(m["external_id"] == ext and not m.get("job_id") for m in matches):
            co = candidates[0]["company"]
            matches.append({
                "job_id": None,
                "company": co,
                "company_key": norm_company(co),
                "occurred_at": dt,
                "channel": "Email",
                "note": "",
                "source": source,
                "external_id": ext,
                "to_email": to,
                "subject": subj,
                "link": link,
            })
        for job in picked:
            seen_jobs.add(job["id"])
            matches.append({
                "job_id": job["id"],
                "company": job["company"],
                "company_key": norm_company(job["company"]),
                "occurred_at": dt,
                "channel": "Email",
                "note": "",
                "source": source,
                "external_id": f"{ext}#{job['id']}" if len(picked) > 1 else ext,
                "to_email": to,
                "subject": subj,
                "link": link,
            })

    # Sent to an unknown address: keep a company-less event only if we
    # already matched nothing — used for coverage reports, not the list.
    if not matches:
        to = tos[0]
        matches.append({
            "job_id": None,
            "company": None,
            "company_key": None,
            "occurred_at": dt,
            "channel": "Email",
            "note": "",
            "source": source,
            "external_id": ext,
            "to_email": to,
            "subject": subj,
            "link": link,
        })
    return matches


def _upsert_event(conn, ev: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO contact_events
            (job_id, company, company_key, occurred_at, channel, note,
             source, external_id, to_email, subject, link)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (source, external_id) DO UPDATE SET
            job_id = COALESCE(EXCLUDED.job_id, contact_events.job_id),
            company = COALESCE(EXCLUDED.company, contact_events.company),
            company_key = COALESCE(EXCLUDED.company_key, contact_events.company_key),
            occurred_at = EXCLUDED.occurred_at,
            channel = EXCLUDED.channel,
            to_email = COALESCE(EXCLUDED.to_email, contact_events.to_email),
            subject = COALESCE(EXCLUDED.subject, contact_events.subject),
            link = COALESCE(EXCLUDED.link, contact_events.link)
        """,
        (
            ev.get("job_id"),
            ev.get("company"),
            ev.get("company_key"),
            ev["occurred_at"],
            ev["channel"],
            ev.get("note") or "",
            ev.get("source") or "manual",
            ev.get("external_id"),
            ev.get("to_email"),
            ev.get("subject"),
            ev.get("link"),
        ),
    )


def sync_sent_mail(conn, fixtures_dir: Path) -> dict[str, int]:
    """Read-only: ingest local sent-mail fixtures and match to jobs."""
    ensure_contact_events(conn)
    by_email, by_host = _job_maps(conn)
    msgs = load_sent_mail(fixtures_dir)
    inserted = 0
    linked = 0
    for msg in msgs:
        for ev in match_sent_message(msg, by_email, by_host):
            _upsert_event(conn, ev)
            inserted += 1
            if ev.get("job_id"):
                linked += 1
    conn.commit()
    return {"messages": len(msgs), "events": inserted, "linked_to_jobs": linked}


def add_manual_event(
    conn,
    *,
    job_id: str | None,
    company: str | None,
    occurred_at: datetime,
    channel: str,
    note: str = "",
    link: str | None = None,
) -> dict[str, Any]:
    if channel not in CHANNELS:
        raise ValueError("channel must be Email, LinkedIn, Applied, or Call")
    ensure_contact_events(conn)
    key = norm_company(company) if company else None
    ext = f"manual:{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
    ev = {
        "job_id": job_id or None,
        "company": company or None,
        "company_key": key,
        "occurred_at": occurred_at,
        "channel": channel,
        "note": (note or "").strip(),
        "source": "manual",
        "external_id": ext,
        "to_email": None,
        "subject": None,
        "link": (link or "").strip() or None,
    }
    _upsert_event(conn, ev)
    conn.commit()
    row = conn.execute(
        "SELECT * FROM contact_events WHERE source = 'manual' AND external_id = %s",
        (ext,),
    ).fetchone()
    return dict(row) if row else ev


def delete_manual_event(conn, event_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM contact_events WHERE id = %s AND source = 'manual' RETURNING id",
        (event_id,),
    )
    gone = cur.fetchone() is not None
    conn.commit()
    return gone


def events_for_job(conn, job_id: str, company: str | None = None) -> list[dict[str, Any]]:
    ensure_contact_events(conn)
    key = norm_company(company) if company else None
    if key:
        rows = conn.execute(
            """
            SELECT * FROM contact_events
            WHERE job_id = %s
               OR (job_id IS NULL AND company_key = %s)
            ORDER BY occurred_at DESC, id DESC
            """,
            (job_id, key),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM contact_events
            WHERE job_id = %s
            ORDER BY occurred_at DESC, id DESC
            """,
            (job_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def latest_by_job(conn, job_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Most recent event per job_id (job-linked events only)."""
    if not job_ids:
        return {}
    ensure_contact_events(conn)
    rows = conn.execute(
        """
        SELECT DISTINCT ON (job_id)
            job_id, occurred_at, channel, source, to_email, subject, note, id, link
        FROM contact_events
        WHERE job_id = ANY(%s)
        ORDER BY job_id, occurred_at DESC, id DESC
        """,
        (job_ids,),
    ).fetchall()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        dt = r["occurred_at"]
        out[r["job_id"]] = {
            "yes": True,
            "date": dt.astimezone(TZ).strftime("%Y-%m-%d") if dt else "",
            "date_label": format_contact_date(dt),
            "channel": r["channel"],
            "label": format_contact_label(dt, r["channel"]),
            "source": r["source"],
            "event_id": r["id"],
            "link": r["link"],
        }
    return out


def serialize_event(ev: dict[str, Any]) -> dict[str, Any]:
    dt = ev.get("occurred_at")
    if isinstance(dt, str):
        dt = _parse_dt(dt)
    return {
        "id": ev.get("id"),
        "job_id": ev.get("job_id"),
        "company": ev.get("company"),
        "occurred_at": dt.astimezone(timezone.utc).isoformat() if isinstance(dt, datetime) else ev.get("occurred_at"),
        "date_label": format_contact_date(dt) if isinstance(dt, datetime) else "",
        "channel": ev.get("channel"),
        "note": ev.get("note") or "",
        "source": ev.get("source"),
        "to_email": ev.get("to_email"),
        "subject": ev.get("subject") or "",
        "label": format_contact_label(dt, ev.get("channel") or "Email") if isinstance(dt, datetime) else "Yes",
        "manual": (ev.get("source") == "manual"),
        "link": ev.get("link"),
    }

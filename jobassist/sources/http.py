"""Polite, read-only HTTP for public job pages/APIs. GET only. Snapshots every live response
under fixtures/<source>/ so runs can be replayed offline (SOURCE_MODE=fixture)."""
import hashlib, json, re, time
from pathlib import Path
import httpx

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
_last = {}


class Blocked(Exception):
    pass


def get(url, *, host_delay=1.5, retries=2, timeout=25, params=None):
    host = re.sub(r"^https?://([^/]+).*", r"\1", url)
    for attempt in range(retries + 1):
        wait = host_delay - (time.time() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.time()
        r = httpx.get(url, params=params, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"},
                      timeout=timeout, follow_redirects=True)
        if r.status_code == 429 or r.status_code >= 500:
            if attempt < retries:
                time.sleep(4 * (attempt + 1))
                continue
            raise Blocked(f"{host} returned {r.status_code} (rate-limited/blocked)")
        if r.status_code in (403, 999):
            raise Blocked(f"{host} returned {r.status_code} (blocked)")
        return r
    raise Blocked(host)


def snap_path(fixtures_dir, source, key, ext):
    d = Path(fixtures_dir) / source
    d.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", key)[:60] + "_" + hashlib.sha1(key.encode()).hexdigest()[:6]
    return d / f"{slug}.{ext}"


PHONE = re.compile(r"(?<!\d)(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")


def save(fixtures_dir, source, key, body, ext):
    """Snapshots never keep phone numbers (hard rule), even the employer's."""
    p = snap_path(fixtures_dir, source, key, ext)
    body = body if isinstance(body, str) else json.dumps(body)
    p.write_text(PHONE.sub("[phone removed]", body))
    return p


def load(fixtures_dir, source, key, ext):
    p = snap_path(fixtures_dir, source, key, ext)
    return p.read_text() if p.exists() else None


def fetch_cached(cfg, source, key, url, ext, max_age_h=None, **kw):
    """live: GET + snapshot (falls back to the snapshot if blocked); fixture: snapshot only.
    max_age_h: in live mode reuse a snapshot younger than this (job pages rarely change)."""
    if max_age_h and cfg.source_mode != "fixture":
        p = snap_path(cfg.fixtures_dir, source, key, ext)
        if p.exists() and time.time() - p.stat().st_mtime < max_age_h * 3600:
            return p.read_text(), "cached"
    if cfg.source_mode == "fixture":
        body = load(cfg.fixtures_dir, source, key, ext)
        if body is None:
            raise Blocked(f"no fixture for {source}:{key}")
        return body, "fixture"
    try:
        r = get(url, **kw)
        if r.status_code >= 400:
            raise Blocked(f"{url} -> {r.status_code}")
        save(cfg.fixtures_dir, source, key, r.text, ext)
        return PHONE.sub("[phone removed]", r.text), "live"
    except (Blocked, httpx.HTTPError) as e:
        body = load(cfg.fixtures_dir, source, key, ext)
        if body is None:
            raise Blocked(str(e)) from e
        return body, f"fixture (live failed: {str(e)[:80]})"

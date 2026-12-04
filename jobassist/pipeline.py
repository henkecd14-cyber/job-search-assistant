"""Ingest -> normalize -> dedupe -> filter -> score -> store. Read-only toward every outside site."""
import json, re
from datetime import datetime, timezone
from psycopg.types.json import Jsonb
from .normalize import Job, clean_text, parse_pay, annualize, remote_scope, employment, canonical_url, dedupe_key
from . import dedupe, filters, score as S
from .embed import embed_passages
from .db import set_status
from .sources import dice, hn, wellfound, linkedin, efc

SOURCES = {
    "dice_gmail": lambda cfg: dice.from_gmail_exports(cfg),
    "dice": lambda cfg: dice.search(cfg),
    "hn": hn.fetch,
    "wellfound": wellfound.fetch,
    "linkedin": linkedin.fetch,
    "efc": efc.fetch,
}


def fetch_all(cfg, names=None):
    jobs, notes, counts = [], [], {}
    for n in names or SOURCES:
        try:
            got, nn = SOURCES[n](cfg)
        except Exception as e:      # one broken source never stops the run
            got, nn = [], [f"{n}: ERROR {str(e)[:200]}"]
        counts[n] = len(got)
        jobs += got
        notes += nn
    return jobs, notes, counts


def normalize(j: Job):
    desc = clean_text(j.description)
    title = clean_text(j.title)[:200]
    lo, hi, unit = parse_pay(j.pay_text or "")
    if hi is None and j.source not in ("dice_gmail",):
        lo, hi, unit = parse_pay(desc[:6000])
    rec = {
        "source": j.source, "source_id": j.source_id, "url": j.url, "title": title, "company": clean_text(j.company)[:120],
        "location": clean_text(j.location)[:200], "description": desc, "pay_min": lo, "pay_max": hi, "pay_unit": unit,
        "pay_annual": annualize(lo, hi, unit), "pay_text_short": (j.pay_text or "")[:80] if hi else "",
        "remote_scope": remote_scope(j.location, j.remote_hint, desc),
        "employment": employment(f"{j.employment_text} {desc[:1500]}"),
        "posted_at": j.posted_at, "sent_to_me": bool(j.extra.get("sent_to_me")), "extra": j.extra,
    }
    rec["canonical_url"] = canonical_url(j.url)
    if j.extra.get("dice_uuid"):
        rec["alias_url"] = f"https://dice.com/job-detail/{j.extra['dice_uuid']}"
    rec["dedupe_key"] = dedupe_key(rec["company"], rec["title"])
    rec["track"] = filters.classify_track(title, desc)
    return rec


def job_id(rec):
    return f"{rec['source']}:{rec['source_id']}"


def process(conn, cfg, raw_jobs):
    recs = [normalize(j) for j in raw_jobs]
    clusters = dedupe.group(recs)
    merged = [dedupe.merge(c) for c in clusters]
    for m in merged:
        m["filter_pass"], m["filter_flags"] = filters.apply(m, cfg)
    from . import tracing
    tracing.setup(cfg)
    prof = S.profile(conn)
    vecs = embed_passages([S.job_text(m)[:2500] for m in merged], cfg.embed_model) if merged else []
    scored = S.rank_jobs(merged, prof, cfg, vecs=vecs) if merged else []
    for m, (total, fit), v in zip(merged, scored, vecs):
        m["fit_score"], m["fit"] = total, fit
        m["embedding"] = v
    stored = store(conn, merged)
    from . import enhance
    estimates = enhance.apply_pay_estimates(conn)
    conn.execute("UPDATE jobs SET on_watchlist = (fit->'watchlist' IS NOT NULL AND fit->'watchlist' != 'null'::jsonb)")
    stored["estimates"] = estimates
    try:
        stored["refilter"] = refilter(conn, cfg)   # staffing / age / remote-unknown ranking for every job
    except Exception as e:
        stored["refilter"] = {"error": str(e)[:200]}
    return {"raw": len(recs), "unique": len(merged), "duplicates_merged": len(recs) - len(merged),
            "passed": sum(1 for m in merged if m["filter_pass"]), "stored_new": stored["new"], "updated": stored["updated"],
            "by_source": _count(recs, "source"), "track": _count([m for m in merged if m["filter_pass"]], "track")}


def _count(rs, k):
    out = {}
    for r in rs:
        out[r[k]] = out.get(r[k], 0) + 1
    return out


def _existing_id(conn, m):
    urls = [s["url"] for s in m["sightings"]] + [m["canonical_url"]]
    row = conn.execute("""SELECT job_id FROM job_sightings WHERE (source, source_id) IN (SELECT unnest(%s::text[]), unnest(%s::text[])) LIMIT 1""",
                       ([s["source"] for s in m["sightings"]], [s["source_id"] for s in m["sightings"]])).fetchone()
    if row:
        return row["job_id"]
    row = conn.execute("SELECT id FROM jobs WHERE canonical_url = ANY(%s) OR dedupe_key=%s LIMIT 1",
                       (urls, m["dedupe_key"] if m["company"] else "__none__")).fetchone()
    return row["id"] if row else None


def store(conn, merged):
    new = upd = 0
    for m in merged:
        jid = _existing_id(conn, m)
        is_new = jid is None
        jid = jid or job_id(m)
        posted = m.get("posted_at")
        conn.execute("""
          INSERT INTO jobs (id, canonical_url, dedupe_key, title, company, location, remote_scope, employment, pay_min, pay_max, pay_unit,
                            pay_annual, posted_at, description, sources, track, filter_pass, filter_flags, skills, fit_score, fit, embedding, raw)
          VALUES (%(id)s,%(cu)s,%(dk)s,%(t)s,%(c)s,%(l)s,%(rs)s,%(e)s,%(pmin)s,%(pmax)s,%(pu)s,%(pa)s,%(pt)s,%(d)s,%(src)s,%(tr)s,%(fp)s,%(ff)s,%(sk)s,%(fs)s,%(fit)s,%(emb)s,%(raw)s)
          ON CONFLICT (id) DO UPDATE SET title=EXCLUDED.title, company=EXCLUDED.company, location=EXCLUDED.location,
             remote_scope=EXCLUDED.remote_scope, employment=EXCLUDED.employment, pay_min=COALESCE(EXCLUDED.pay_min, jobs.pay_min),
             pay_max=COALESCE(EXCLUDED.pay_max, jobs.pay_max), pay_unit=COALESCE(EXCLUDED.pay_unit, jobs.pay_unit),
             pay_annual=COALESCE(EXCLUDED.pay_annual, jobs.pay_annual),
             description=CASE WHEN length(EXCLUDED.description) >= length(jobs.description) THEN EXCLUDED.description ELSE jobs.description END,
             sources=(SELECT array_agg(DISTINCT s) FROM unnest(jobs.sources || EXCLUDED.sources) s),
             track=EXCLUDED.track, filter_pass=EXCLUDED.filter_pass, filter_flags=EXCLUDED.filter_flags, skills=EXCLUDED.skills,
             fit_score=EXCLUDED.fit_score, fit=CASE WHEN jobs.fit ? 'rationale' THEN EXCLUDED.fit || jsonb_build_object('rationale', jobs.fit->'rationale') ELSE EXCLUDED.fit END,
             embedding=EXCLUDED.embedding, last_seen=now(), raw=EXCLUDED.raw""",
            {"id": jid, "cu": m["canonical_url"], "dk": m["dedupe_key"], "t": m["title"], "c": m["company"], "l": "; ".join(m["locations"])[:300] or m["location"],
             "rs": m["remote_scope"], "e": m["employment"], "pmin": m["pay_min"], "pmax": m["pay_max"], "pu": m["pay_unit"], "pa": m["pay_annual"],
             "pt": posted if posted and re.match(r"\d{4}-\d{2}-\d{2}", str(posted)) else None, "d": m["description"],
             "src": m["sources"], "tr": m["track"], "fp": m["filter_pass"], "ff": Jsonb(m["filter_flags"]),
             "sk": [x["skill"] for x in m["fit"]["matched"]] + [g["skill"] for g in m["fit"]["gaps"]],
             "fs": m["fit_score"], "fit": Jsonb(m["fit"]), "emb": m["embedding"],
             "raw": Jsonb({"sightings": m["sightings"], "extra": m.get("extra"), "pay_text": m.get("pay_text_short"), "sent_to_me": m["sent_to_me"]})})
        for s in m["sightings"]:
            conn.execute("""INSERT INTO job_sightings (job_id, source, source_id, url) VALUES (%s,%s,%s,%s)
                            ON CONFLICT (source, source_id) DO UPDATE SET job_id=EXCLUDED.job_id, seen_at=now()""",
                         (jid, s["source"], s["source_id"], s["url"]))
        has_app = conn.execute("SELECT 1 FROM applications WHERE job_id=%s", (jid,)).fetchone()
        if not has_app:
            set_status(conn, jid, "sent_to_me" if m["sent_to_me"] else "new", actor="system",
                       note="arrived in Gmail (Dice)" if m["sent_to_me"] else None)
        new += is_new
        upd += not is_new
    return {"new": new, "updated": upd}


def add_rationales(conn, cfg, top_n=None, only_missing=True):
    """LLM rationale for the top-N passing jobs (Gemini by default). Deterministic score is unchanged."""
    prof = S.profile(conn)
    rows = conn.execute("""SELECT * FROM jobs WHERE filter_pass ORDER BY fit_score DESC LIMIT %s""", (top_n or cfg.rationale_top_n,)).fetchall()
    done, errors = 0, []
    for r in rows:
        if only_missing and (r["fit"] or {}).get("rationale"):
            continue
        r["pay_text_short"] = (r["raw"] or {}).get("pay_text")
        try:
            rat = S.rationale(r, r["fit"], prof, cfg)
        except Exception as e:
            errors.append(f"{r['id']}: {str(e)[:160]}")
            continue
        conn.execute("UPDATE jobs SET fit = fit || jsonb_build_object('rationale', %s::jsonb) WHERE id=%s", (json.dumps(rat), r["id"]))
        done += 1
    return {"rationales": done, "errors": errors}


def refilter(conn, cfg):
    """Re-apply current filter settings and the pay component of the fit score to every saved job.
    Does not fetch sources, does not call the LLM, and does not change tracker statuses."""
    from psycopg.types.json import Jsonb
    from . import score as S
    from .normalize import norm_company
    rows = conn.execute("SELECT * FROM jobs").fetchall()
    try:
        staffing = {x["company_key"]: x["is_staffing"] for x in conn.execute("SELECT company_key, is_staffing FROM company_profiles").fetchall()}
    except Exception:
        staffing = {}
    before = sum(1 for r in rows if r["filter_pass"])
    changed = added = dropped = 0
    for r in rows:
        job = dict(r)
        track = filters.classify_track(job["title"], job.get("description") or "")
        if track != r["track"]:
            conn.execute("UPDATE jobs SET track=%s WHERE id=%s", (track, r["id"]))
            job["track"] = track
        ok, flags = filters.apply(job, cfg)
        fit, total = S.retotal(r["fit"] or {}, job, cfg, staffing.get(norm_company(job.get("company") or "")))
        score_val = total if total is not None else r["fit_score"]
        hit = (fit or {}).get("watchlist")
        watched = bool(hit)
        if ok != r["filter_pass"] or flags != r["filter_flags"] or (total is not None and total != r["fit_score"]) or watched != bool(r.get("on_watchlist")) or fit != (r["fit"] or {}):
            conn.execute(
                "UPDATE jobs SET filter_pass=%s, filter_flags=%s, fit=%s, fit_score=COALESCE(%s, fit_score), on_watchlist=%s WHERE id=%s",
                (ok, Jsonb(flags), Jsonb(fit), score_val, watched, r["id"]),
            )
            changed += 1
            if ok and not r["filter_pass"]:
                added += 1
            if (not ok) and r["filter_pass"]:
                dropped += 1
    from . import enhance
    estimates = enhance.apply_pay_estimates(conn)
    after = conn.execute("SELECT count(*) n FROM jobs WHERE filter_pass").fetchone()["n"]
    return {"before": before, "after": after, "changed": changed, "added": added, "dropped": dropped,
            "estimates": estimates,
            "filters": {"min_annual": cfg.min_annual, "min_hourly": cfg.min_hourly,
                        "remote_only": cfg.remote_only, "tracks": list(cfg.tracks), "pay_unknown": cfg.pay_unknown}}

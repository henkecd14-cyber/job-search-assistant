"""Local API for the review UI. Binds to 127.0.0.1 only.

  /workspace/job-assistant/.venv/bin/uvicorn jobassist.server:app --host 127.0.0.1 --port 8010

There is no endpoint that applies, emails, or messages anyone. Status changes come only from her clicks.
"""
import threading
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import json
from pathlib import Path
from .config import Config, get_config, invalidate_settings_cache
from .db import connect, set_status, STATUSES, read_settings, write_settings, init_schema
from . import llm, tracing, pipeline
from .glossary import family_of, glossary_payload
from .normalize import norm_company
from .contacts import contact_map, posting_url
from .ui_prefs import read_ui_prefs, write_ui_prefs, DEFAULT_USER, merge_ui_prefs
from .contact_events import (
    latest_by_job, events_for_job, add_manual_event, delete_manual_event,
    sync_sent_mail, serialize_event, CHANNELS, _parse_dt,
)
from .company_card import build_company_card
from .auth import (
    auth_middleware, check_password, issue_token, set_session_cookie,
    clear_session_cookie, request_authorized, record_failure,
    password_configured, too_many_failures, retry_after_s,
)
from .owner import owner

app = FastAPI(title="Job search assistant (local)", docs_url=None, redoc_url=None, openapi_url=None)
_run_lock = threading.Lock()
app.middleware("http")(auth_middleware)


@app.on_event("startup")
def _startup():
    cfg = get_config()
    tracing.setup(cfg)
    init_schema(connect(cfg))


def _c():
    return connect(get_config())


def _num(v):
    return float(v) if v is not None else None


def _staffing_map(c):
    try:
        rows = c.execute("SELECT company_key, is_staffing FROM company_profiles").fetchall()
        return {r["company_key"]: bool(r["is_staffing"]) for r in rows}
    except Exception:
        return {}


def _skill_tags(fit, n=3):
    tags = []
    for status in ("HAVE", "PARTIAL"):
        for m in (fit or {}).get("matched") or []:
            name = (m or {}).get("skill")
            if name and m.get("status") == status and name not in tags:
                tags.append(name)
            if len(tags) >= n:
                return tags
    return tags


def _summary(r, staffing=None, contacts=None, contacted=None):
    fit = r.get("fit") or {}
    rat = fit.get("rationale") or {}
    key = norm_company(r["company"] or "")
    is_staffing = None if not staffing or key not in staffing else staffing[key]
    if fit.get("staffing") is not None:   # company profile OR agency cues in the name / posting
        is_staffing = bool(fit["staffing"])
    adj = fit.get("adjustments") or []
    contact = (contacts or {}).get(r["id"]) or {}
    return {"id": r["id"], "title": r["title"], "company": r["company"], "location": r["location"], "remote_scope": r["remote_scope"],
            "employment": r["employment"], "pay_min": _num(r["pay_min"]), "pay_max": _num(r["pay_max"]), "pay_unit": r["pay_unit"],
            "track": r["track"], "filter_pass": r["filter_pass"], "fit_score": _num(r["fit_score"]), "sources": r["sources"],
            "status": r.get("status"), "url": r["canonical_url"], "apply_url": posting_url(r["canonical_url"]),
            "contact_email": contact.get("email"), "contact_name": contact.get("name"),
            "contact_source": contact.get("source"), "contact_source_url": contact.get("source_url"),
            "posted_at": str(r["posted_at"] or "")[:10],
            "found_at": str(r["first_seen"] or "")[:10] if r.get("first_seen") else None,
            "have": fit.get("have"), "partial": fit.get("partial"), "gap": fit.get("gap"), "verdict": rat.get("verdict"),
            "sent_to_me": (r.get("raw") or {}).get("sent_to_me", False),
            "flags": [f["msg"] for f in r["filter_flags"] if f["ok"] is not True]
                     + [a["why"] for a in adj if a.get("code") == "stale"],
            "age_days": fit.get("age_days"),
            "stale": any(a.get("code") == "stale" for a in adj),
            "rank_adjustments": adj,
            "base_score": fit.get("base_total"),
            "on_watchlist": bool(r.get("on_watchlist")),
            "watchlist_boost": ((fit.get("watchlist") or {}).get("boost") if r.get("on_watchlist") else None),
            "watchlist_term": ((fit.get("watchlist") or {}).get("term") if r.get("on_watchlist") else None),
            "pay_estimate": _num(r.get("pay_estimate")),
            "pay_estimate_n": r.get("pay_estimate_n"),
            "follow_up_on": str(r["follow_up_on"]) if r.get("follow_up_on") else None,
            "title_family": family_of(r["title"]),
            "skills": _skill_tags(fit),
            "gap_skills": [g.get("skill") for g in (fit.get("gaps") or []) if g.get("skill")],
            "n_tools": fit.get("n_tools"),
            "is_staffing": is_staffing,
            "contacted": contacted if contacted else _applied_contact(r)}


def _applied_contact(r):
    """Her own status click (applied/interview/offer) counts as contact. Never set by the system."""
    st = r.get("status")
    if st in ("applied", "interview", "offer") and r.get("status_at"):
        from .contact_events import format_contact_label, format_contact_date
        dt = r["status_at"]
        return {"yes": True, "date": str(dt)[:10], "date_label": format_contact_date(dt), "channel": "Applied",
                "label": format_contact_label(dt, "Applied"), "source": "status", "link": posting_url(r.get("canonical_url"))}
    return {"yes": False, "label": "No"}


def _merged_contacts(c):
    """Recruiter contacts: emails sent to her first, then emails published on the posting itself."""
    out = {k: dict(v, source="Recruiter email to you") for k, v in contact_map(c, get_config().fixtures_dir).items()}
    try:
        for r in c.execute("SELECT DISTINCT ON (job_id) job_id, email, name, source_url, source_kind FROM public_contacts ORDER BY job_id, id").fetchall():
            out.setdefault(r["job_id"], {"email": r["email"], "name": r["name"], "source": "Listed in the job post", "source_url": r["source_url"]})
    except Exception:
        pass
    return out




from fastapi import Request
from fastapi.responses import JSONResponse


class LoginIn(BaseModel):
    password: str


def _last_fetch(c):
    """Most recent LIVE fetch (eval / re-score runs are not fetches)."""
    try:
        r = c.execute("SELECT id, started_at, finished_at FROM runs WHERE stats->>'mode' = 'live' ORDER BY started_at DESC LIMIT 1").fetchone()
    except Exception:
        return None
    sched = Path(__file__).resolve().parents[1] / "state" / "last_daily_fetch"
    return {"id": r["id"], "started_at": str(r["started_at"]), "finished_at": str(r["finished_at"]) if r["finished_at"] else None,
            "scheduled_daily": sched.exists()} if r else {"id": None, "scheduled_daily": sched.exists()}


@app.post("/api/login")
def api_login(body: LoginIn, request: Request):
    """Set a session cookie. Does not send mail or expose job data."""
    if not password_configured():
        raise HTTPException(503, "Dashboard password is not configured.")
    if too_many_failures():
        return JSONResponse({"detail": "Too many wrong passwords. Try again in a few minutes."},
                            status_code=429, headers={"Retry-After": str(retry_after_s()), "Cache-Control": "no-store"})
    if not check_password(body.password or ""):
        record_failure()
        raise HTTPException(401, "Incorrect password")
    resp = JSONResponse({"ok": True})
    set_session_cookie(resp, request, issue_token())
    return resp


@app.post("/api/logout")
def api_logout():
    resp = JSONResponse({"ok": True})
    clear_session_cookie(resp)
    return resp


@app.get("/api/auth/session")
def api_session(request: Request):
    if request_authorized(request):
        return {"ok": True}
    raise HTTPException(401, "Unauthorized")


@app.get("/api/me")
def api_me():
    """Display name for the signed-in owner. Email is not included."""
    o = owner()
    return {"name": o["name"], "short_name": o["short_name"], "place": o["place"]}


@app.get("/api/health")
def health():
    cfg = get_config()
    c = _c()
    n = c.execute("""SELECT count(*) jobs, count(*) FILTER (WHERE filter_pass) passed,
                     (SELECT count(*) FROM applications WHERE status NOT IN ('new','sent_to_me')) tracked FROM jobs""").fetchone()
    by_status = dict((r["status"], r["n"]) for r in c.execute("SELECT status, count(*) n FROM applications a JOIN jobs j ON j.id=a.job_id WHERE j.filter_pass GROUP BY 1").fetchall())
    by_source = dict((r["s"], r["n"]) for r in c.execute("SELECT unnest(sources) s, count(*) n FROM jobs WHERE filter_pass GROUP BY 1").fetchall())
    last = c.execute("SELECT id, started_at, finished_at, stats FROM runs ORDER BY started_at DESC LIMIT 1").fetchone()
    init_schema(c)
    settings = read_settings(c)
    kpis = c.execute("""SELECT
            count(*) FILTER (WHERE first_seen::date = CURRENT_DATE) AS new_today,
            count(*) FILTER (WHERE filter_pass) AS passing,
            count(*) FILTER (WHERE filter_pass AND a.status = 'interested') AS interested,
            count(*) FILTER (WHERE filter_pass AND a.status IN ('new','sent_to_me')) AS awaiting,
            count(*) FILTER (WHERE filter_pass AND track LIKE '%B%') AS track_b,
            count(*) FILTER (WHERE filter_pass AND pay_max IS NULL) AS no_pay,
            count(*) FILTER (WHERE first_seen::date < CURRENT_DATE) AS earlier
         FROM jobs j LEFT JOIN applications a ON a.job_id = j.id""").fetchone()
    ev = Path(cfg.state_dir) / "evals" / "latest.json"
    ndcg = None
    if ev.exists():
        try:
            ndcg = json.loads(ev.read_text()).get("ranking", {}).get("ndcg@10")
        except Exception:
            ndcg = None
    quality = {
        "track_b_passing": kpis["track_b"],
        "passed": kpis["passing"],
        "no_pay_passing": kpis["no_pay"],
        "ndcg_at_10": ndcg,
        "track_b_note": (f"Only {kpis['track_b']} Geneva-type roles passed, so this track is thin"
                         if kpis["track_b"] < 10 else f"{kpis['track_b']} Geneva-type (track B) roles currently pass."),
        "pay_note": f"{kpis['no_pay']} of {kpis['passing']} jobs don't list pay; kept and flagged" if settings["pay_unknown"] == "keep"
                    else f"{kpis['no_pay']} of {kpis['passing']} jobs don't list pay.",
        "new_today_note": (
            f"First day of records — all {kpis['new_today']} jobs were first seen today, so this is the full set, not a daily increment."
            if kpis["earlier"] == 0 else
            f"{kpis['new_today']} first seen today; {kpis['earlier']} from earlier days."
        ),
        "ranking_note": (
            f"Ranking eval score (NDCG@10 {ndcg}, from latest evals) is optimistic: test labels were set by the assistant, not you. "
            "It gets more reliable as you mark jobs Interested or Skip."
            if ndcg is not None else "No ranking eval has been run yet."
        ),
    }
    return {"ok": True, **n, "by_status": by_status, "by_source": by_source, "llm": llm.status(cfg), "tracing": cfg.tracing,
            "graph_store": cfg.graph_store, "filters": settings, "kpis": {**{k: kpis[k] for k in ("new_today", "passing", "interested", "awaiting")}, "scanned": n["jobs"]},
            "quality": quality,
            "last_run": {"id": last["id"], "started_at": str(last["started_at"]), "finished_at": str(last["finished_at"]) if last.get("finished_at") else None, "finished": bool(last["finished_at"])} if last else None,
            "last_fetch": _last_fetch(c),
            "statuses": STATUSES}


@app.get("/api/jobs")
def jobs(track: str | None = None, status: str | None = None, passed: int = 1, q: str | None = None,
         source: str | None = None, gap: str | None = None, limit: int = 150):
    where, args = ["TRUE"], []
    if passed:
        where.append("j.filter_pass")
    if track:
        where.append("j.track LIKE %s"); args.append(f"%{track}%")
    if status:
        where.append("a.status = %s"); args.append(status)
    if source:
        where.append("%s = ANY(j.sources)"); args.append(source)
    if q:
        where.append("(j.title ILIKE %s OR j.company ILIKE %s OR j.description ILIKE %s)"); args += [f"%{q}%"] * 3
    if gap:
        where.append("""EXISTS (
            SELECT 1 FROM jsonb_array_elements(COALESCE(j.fit->'gaps', '[]'::jsonb)) g
            WHERE g->>'skill' = %s
        )""")
        args.append(gap)
    c = _c()
    rows = c.execute(f"""SELECT j.*, a.status, a.follow_up_on, a.follow_up_note,
                            (SELECT max(at) FROM status_events se WHERE se.job_id=j.id AND se.to_status=a.status) AS status_at
                            FROM jobs j JOIN applications a ON a.job_id=j.id
                            WHERE {' AND '.join(where)} ORDER BY j.fit_score DESC NULLS LAST LIMIT %s""", (*args, limit)).fetchall()
    staffing = _staffing_map(c)
    contacts = _merged_contacts(c)
    contacted = latest_by_job(c, [r["id"] for r in rows])
    return [_summary(r, staffing, contacts, contacted.get(r["id"])) for r in rows]


@app.get("/api/jobs/{job_id:path}")
def job(job_id: str):
    c = _c()
    r = c.execute("""SELECT j.*, a.status, a.note, a.follow_up_on, a.follow_up_note,
        (SELECT max(at) FROM status_events se WHERE se.job_id=j.id AND se.to_status=a.status) AS status_at
        FROM jobs j JOIN applications a ON a.job_id=j.id WHERE j.id=%s""", (job_id,)).fetchone()
    if not r:
        raise HTTPException(404, "not found")
    hist = c.execute("SELECT from_status, to_status, actor, note, at FROM status_events WHERE job_id=%s ORDER BY at", (job_id,)).fetchall()
    sights = c.execute("SELECT source, source_id, url, seen_at FROM job_sightings WHERE job_id=%s ORDER BY seen_at", (job_id,)).fetchall()
    latest = latest_by_job(c, [job_id])
    out = _summary(r, _staffing_map(c), _merged_contacts(c), latest.get(job_id))
    from . import enhance
    recs = enhance.match_recruiters(c, r)
    evs = events_for_job(c, job_id, r["company"])
    out.update({"description": (r["description"] or "")[:9000], "fit": r["fit"], "filter_flags": r["filter_flags"], "note": r["note"],
                "follow_up_on": str(r["follow_up_on"]) if r.get("follow_up_on") else None, "follow_up_note": r.get("follow_up_note"),
                "recruiters": recs,
                "contact_events": [serialize_event(e) for e in evs],
                "history": [dict(h, at=str(h["at"])) for h in hist], "sightings": [dict(s, seen_at=str(s["seen_at"])) for s in sights]})
    return out


class StatusIn(BaseModel):
    job_id: str
    status: str
    note: str | None = None
    follow_up_on: str | None = None   # YYYY-MM-DD, user-entered; system never sets applied
    follow_up_note: str | None = None


@app.post("/api/status")
def status(s: StatusIn):
    c = _c()
    try:
        set_status(c, s.job_id, s.status, actor="christina", note=s.note,
                   follow_up_on=s.follow_up_on or None, follow_up_note=s.follow_up_note)
    except (ValueError, PermissionError) as e:
        raise HTTPException(400, str(e))
    learned = None
    if s.status in ("interested", "skipped"):
        from . import enhance
        from .db import write_settings, read_settings
        from .config import get_config, invalidate_settings_cache
        weights, meta = enhance.learn_weights(c, prior=(get_config().rank_weights or enhance.DEFAULT_WEIGHTS))
        if meta.get("learned"):
            cur = read_settings(c)
            write_settings(c, cur["min_annual"], cur["min_hourly"], cur["pay_unknown"], cur["remote_only"], cur["tracks"],
                           rank_weights=weights)
            n = enhance.apply_learned_weights(c, weights)
            meta["jobs_retotaled"] = n
        learned = meta
    return {"ok": True, "learned": learned}


class RunIn(BaseModel):
    mode: str = "fixture"          # fixture (fast, replay snapshots) | live (fetch sources now)
    sources: list[str] | None = None
    provider: str | None = None


@app.post("/api/runs")
def start_run(r: RunIn):
    from . import graph
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "a run is already in progress")
    try:
        cfg = get_config(source_mode=r.mode, llm_provider=r.provider)
        return graph.start(cfg, sources=r.sources, mode=r.mode)
    finally:
        _run_lock.release()


@app.get("/api/runs")
def runs():
    rows = _c().execute("SELECT id, started_at, finished_at, stats FROM runs ORDER BY started_at DESC LIMIT 10").fetchall()
    return [{"id": x["id"], "started_at": str(x["started_at"]), "finished": bool(x["finished_at"]),
             "recorded": (x["stats"] or {}).get("recorded")} for x in rows]


@app.get("/api/runs/{run_id}")
def run(run_id: str):
    from . import graph
    return graph.pending(run_id)


class ApproveIn(BaseModel):
    decisions: dict[str, str]


@app.post("/api/runs/{run_id}/approve")
def approve(run_id: str, a: ApproveIn):
    from . import graph
    bad = {k: v for k, v in a.decisions.items() if v not in ("interested", "skipped", "viewed")}
    if bad:
        raise HTTPException(400, f"review decisions must be interested / skipped / viewed: {bad}")
    return graph.resume(run_id, a.decisions)



@app.get("/api/settings")
def get_settings():
    return read_settings(_c())


@app.get("/api/settings/defaults")
def get_settings_defaults():
    """Defaults from the server's environment (.env), not the saved settings. Used by Settings > Reset."""
    c = Config()
    return {"min_annual": c.min_annual, "min_hourly": c.min_hourly, "remote_only": c.remote_only,
            "tracks": list(c.tracks), "pay_unknown": c.pay_unknown, "watchlist": list(c.watchlist)}


class SettingsIn(BaseModel):
    min_annual: int
    min_hourly: float
    remote_only: bool = True
    tracks: list[str]
    pay_unknown: str = "keep"
    watchlist: list[str] | None = None


@app.post("/api/settings")
def post_settings(s: SettingsIn):
    try:
        return write_settings(_c(), s.min_annual, s.min_hourly, s.pay_unknown, s.remote_only, s.tracks, watchlist=s.watchlist)
    except ValueError as e:
        raise HTTPException(400, str(e))


class RefilterIn(BaseModel):
    min_annual: int | None = None
    min_hourly: float | None = None
    remote_only: bool | None = None
    tracks: list[str] | None = None
    pay_unknown: str | None = None
    watchlist: list[str] | None = None


@app.post("/api/refilter")
def refilter(body: RefilterIn):
    """Save any provided settings, then re-apply filters to every saved job. No fetch, no email, no status changes."""
    c = _c()
    cur = read_settings(c)
    merged = {
        "min_annual": body.min_annual if body.min_annual is not None else cur["min_annual"],
        "min_hourly": body.min_hourly if body.min_hourly is not None else cur["min_hourly"],
        "pay_unknown": body.pay_unknown if body.pay_unknown is not None else cur["pay_unknown"],
        "remote_only": body.remote_only if body.remote_only is not None else cur["remote_only"],
        "tracks": body.tracks if body.tracks is not None else cur["tracks"],
        "watchlist": body.watchlist if body.watchlist is not None else cur.get("watchlist"),
    }
    try:
        settings = write_settings(c, **merged)
    except ValueError as e:
        raise HTTPException(400, str(e))
    cfg = get_config()
    stats = pipeline.refilter(c, cfg)
    return {"settings": settings, "refilter": stats}



@app.get("/api/gaps")
def gaps(min_score: float = 70):
    from . import enhance
    return enhance.gap_report(_c(), min_score=min_score)


@app.post("/api/digest")
def digest():
    """Write a local daily digest PDF of the top 10. Never emailed or sent."""
    from . import enhance
    from .config import get_config
    return enhance.write_digest_pdf(_c(), get_config())



@app.get("/api/glossary")
def glossary():
    return glossary_payload(_c())


@app.get("/api/coach/{job_id:path}")
def get_coach(job_id: str):
    """Cached company profile and coaching brief, if any. Does not generate and does not send."""
    from . import coach
    c = _c()
    r = c.execute("SELECT j.*, a.status FROM jobs j JOIN applications a ON a.job_id=j.id WHERE j.id=%s", (job_id,)).fetchone()
    if not r:
        raise HTTPException(404, "not found")
    company = coach.get_company_profile(c, r["company"])
    brief = coach.get_brief(c, job_id)
    return {
        "job_id": job_id,
        "company": None if not company else {
            "display_name": company["display_name"],
            "profile": company["profile"],
            "sources": company["sources"],
            "is_staffing": company["is_staffing"],
            "fetched_at": str(company["fetched_at"]),
        },
        "brief": None if not brief else {"brief": brief["brief"], "model": brief["model"], "generated_at": str(brief["generated_at"])},
    }


class CoachIn(BaseModel):
    refresh: bool = False
    research: bool = True


@app.post("/api/coach/{job_id:path}")
def post_coach(job_id: str, body: CoachIn | None = None):
    """Generate (or refresh) the company profile and coaching/outreach drafts. Drafts only; nothing is sent."""
    from . import coach
    from .config import get_config
    body = body or CoachIn()
    c = _c()
    r = c.execute("SELECT j.*, a.status FROM jobs j JOIN applications a ON a.job_id=j.id WHERE j.id=%s", (job_id,)).fetchone()
    if not r:
        raise HTTPException(404, "not found")
    cfg = get_config()
    company = coach.get_company_profile(c, r["company"])
    if body.research and (body.refresh or not company):
        company = coach.research_company(c, r["company"], cfg)
    brief_row = coach.generate_brief(c, dict(r), cfg, company_row=company, force=body.refresh or not coach.get_brief(c, job_id))
    return {
        "job_id": job_id,
        "company": None if not company else {
            "display_name": company["display_name"],
            "profile": company["profile"],
            "sources": company["sources"],
            "is_staffing": company["is_staffing"],
            "fetched_at": str(company["fetched_at"]),
        },
        "brief": {"brief": brief_row["brief"], "model": brief_row["model"], "generated_at": str(brief_row["generated_at"])},
        "emailed": False,
    }


@app.get("/api/llm-usage")
def llm_usage():
    """Totals and averages for the Settings AI usage panel. Does not call any model."""
    from .usage import summarize
    cfg = get_config()
    tracing.setup(cfg)
    c = connect(cfg)
    return summarize(c, cfg)



# ---- Fit X-ray, Outreach Studio, claims audit (read/draft only; nothing is sent) ----
def _job_row(c, job_id):
    r = c.execute("SELECT j.*, a.status FROM jobs j JOIN applications a ON a.job_id=j.id WHERE j.id=%s", (job_id,)).fetchone()
    if not r:
        raise HTTPException(404, "not found")
    return dict(r)


@app.get("/api/fit-xray/{job_id:path}")
def fit_xray(job_id: str):
    """Score components for one job as point contributions, with the formula. Reads stored scorer output only."""
    from . import fit_xray as fx
    return fx.xray(_job_row(_c(), job_id))


def _draft_payload(d, job, cfg):
    from . import claims
    text = "\n".join(x for x in [d.get("subject") or "", d.get("body") or ""] if x)
    results = claims.audit(text, job, claims.load_profile_text(cfg))
    return {"kind": d["kind"], "subject": d.get("subject") or "", "body": d["body"], "model": d.get("model"),
            "provider": d.get("provider"), "fallback_reason": d.get("fallback_reason"),
            "generated_at": str(d["generated_at"]), "audit": results, "audit_summary": claims.summary(results)}


@app.get("/api/outreach/{job_id:path}")
def get_outreach(job_id: str):
    """Cached Studio drafts for a job (does not call a model)."""
    from . import coach
    c = _c()
    job = _job_row(c, job_id)
    cfg = get_config()
    return {"job_id": job_id, "kinds": {k: v["label"] for k, v in coach.DRAFT_KINDS.items()},
            "drafts": {k: _draft_payload(d, job, cfg) for k, d in coach.list_drafts(c, job_id).items()},
            "sent": False}


class DraftIn(BaseModel):
    job_id: str
    kind: str


@app.post("/api/outreach-draft")
def post_outreach_draft(body: DraftIn):
    """Generate one draft (Gemini, Claude fallback; logged to llm_calls). A draft only; there is no send path."""
    from . import coach
    if body.kind not in coach.DRAFT_KINDS:
        raise HTTPException(400, f"kind must be one of {sorted(coach.DRAFT_KINDS)}")
    c = _c()
    job = _job_row(c, body.job_id)
    cfg = get_config()
    try:
        d = coach.generate_draft(c, job, cfg, body.kind)
    except Exception as e:
        raise HTTPException(502, f"Draft failed: {str(e)[:300]}")
    return _draft_payload(d, job, cfg)


class AuditIn(BaseModel):
    text: str
    job_id: str | None = None


@app.post("/api/claims-audit")
def post_claims_audit(body: AuditIn):
    """Deterministic claims audit of any draft text. No model call."""
    from . import claims
    cfg = get_config()
    job = _job_row(_c(), body.job_id) if body.job_id else {}
    results = claims.audit(body.text, job, claims.load_profile_text(cfg))
    return {"results": results, "summary": claims.summary(results)}


# ---- Evidence timeline, CSV export, friction warnings (read-only) ----
def _job_skills(job):
    fit = (job or {}).get("fit") or {}
    req = [{"skill": m["skill"], "status": m.get("status", "HAVE")} for m in fit.get("matched") or []]
    req += [{"skill": g["skill"], "status": "GAP"} for g in fit.get("gaps") or []]
    return req


def _timeline_inputs(job_id, q, start, end, groups):
    from . import timeline as tl
    cfg = get_config()
    c = _c()
    events, skipped = tl.build_events(cfg, c)
    job = _job_row(c, job_id) if job_id else None
    gs = [g for g in (groups or "").split(",") if g]
    shown = tl.filter_events(events, q or "", start, end, gs)
    return tl, events, skipped, shown, job


@app.get("/api/timeline")
def get_timeline(job_id: str | None = None, q: str = "", start: str | None = None, end: str | None = None, groups: str = ""):
    """Filtered, month-grouped evidence timeline. Highlights events that match the job's required skills."""
    tl, events, skipped, shown, job = _timeline_inputs(job_id, q, start, end, groups)
    req = _job_skills(job)
    evid = tl.evidence_rows(events, req) if job else None
    wanted = {r["skill"] for r in req}
    shown = [{**e, "job_match": [s for s in e["skills"] if s in wanted]} for e in shown]
    return {"months": tl.group_by_month(shown), "count": len(shown), "total": len(events),
            "groups": tl.GROUPS, "group_counts": tl.group_counts(events), "evidence": evid,
            "skipped": skipped, "method": tl.STRENGTH_METHOD}


@app.get("/api/timeline.csv")
def get_timeline_csv(job_id: str, q: str = "", start: str | None = None, end: str | None = None, groups: str = ""):
    """CSV of the filtered timeline (UTF-8 with BOM, metadata rows first). Download only; nothing is sent."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from fastapi.responses import Response
    tl, events, skipped, shown, job = _timeline_inputs(job_id, q, start, end, groups)
    day = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    body = tl.timeline_csv(shown, job["title"], job["company"] or "", job.get("fit_score"), day)
    name = tl.csv_filename(job["company"] or "", day)
    return Response(content=body.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/warnings/{job_id:path}")
def get_warnings(job_id: str):
    """Friction warnings for one job, with the severity method. Derived from stored data only."""
    from . import friction, enhance
    c = _c()
    job = _job_row(c, job_id)
    rep = enhance.gap_report(c, min_score=70)
    counts = {g["skill"]: g["n"] for g in rep.get("gaps", [])}
    staffing = _staffing_map(c).get(norm_company(job["company"] or ""))
    return {"job_id": job_id, "warnings": friction.build_warnings(job, counts, rep.get("jobs"), staffing),
            "method": friction.METHOD}


@app.get("/api/company-cards")
def company_cards():
    """Stored company facts plus job counts. Does not research or invent missing fields."""
    c = _c()
    profiles = {r["company_key"]: r for r in c.execute("SELECT company_key, display_name, profile FROM company_profiles").fetchall()}
    rows = c.execute("SELECT company, count(*) AS n, max(fit_score) AS best FROM jobs GROUP BY company").fetchall()
    by_name = {}
    for r in rows:
        name = r["company"] or ""
        key = norm_company(name)
        rec = {"name": name, "jobs": int(r["n"] or 0), "best_fit": (float(r["best"]) if r["best"] is not None else None)}
        prof = profiles.get(key)
        if prof:
            rec["display_name"] = prof.get("display_name") or None
            raw = prof.get("profile") or {}
            if isinstance(raw, str):
                import json as _json
                raw = _json.loads(raw)
            def _txt(*keys):
                for k in keys:
                    v = raw.get(k)
                    if isinstance(v, str) and v.strip():
                        return v.strip()
                return None
            rec["industry"] = _txt("industry")
            rec["size"] = _txt("size")
            rec["hq"] = _txt("hq")
            rec["website"] = _txt("website")
            rec["blurb"] = _txt("what_they_do", "blurb")
            rec["funding"] = _txt("funding_or_public")
            gd = raw.get("glassdoor") if isinstance(raw.get("glassdoor"), dict) else None
            rec["glassdoor_rating"] = gd.get("rating") if gd else None
            rec["glassdoor_reviews"] = gd.get("n_reviews") if gd else None
            rec["linkedin"] = _txt("linkedin_url")
            rec["has_details"] = any(rec.get(k) for k in ("industry", "size", "hq", "website", "blurb", "funding", "glassdoor_rating"))
        by_name[name] = rec
    return {"companies": by_name}



class UiPrefsIn(BaseModel):
    prefs: dict | None = None
    user_id: str | None = None
    replace: bool = False


@app.get("/api/ui-prefs")
def get_ui_prefs(user_id: str | None = None):
    """Return merged UI layout prefs for this user. Missing keys use code defaults."""
    uid = (user_id or DEFAULT_USER).strip() or DEFAULT_USER
    return read_ui_prefs(_c(), uid)


@app.post("/api/ui-prefs")
def post_ui_prefs(body: UiPrefsIn):
    """Merge (or replace, if requested) UI prefs. Never drops unknown keys. Does not email or apply."""
    uid = (body.user_id or DEFAULT_USER).strip() or DEFAULT_USER
    return write_ui_prefs(_c(), body.prefs or {}, user_id=uid, replace=bool(body.replace))


class ContactIn(BaseModel):
    job_id: str | None = None
    company: str | None = None
    occurred_at: str | None = None  # YYYY-MM-DD or ISO; never invented
    channel: str
    note: str | None = None
    link: str | None = None


@app.get("/api/contacts")
def get_contacts(job_id: str | None = None, company: str | None = None):
    """List stored contact events. Read-only."""
    if not job_id and not company:
        raise HTTPException(400, "job_id or company is required")
    c = _c()
    evs = events_for_job(c, job_id or "", company)
    latest = latest_by_job(c, [job_id] if job_id else [])
    return {
        "events": [serialize_event(e) for e in evs],
        "contacted": latest.get(job_id) if job_id else None,
        "channels": list(CHANNELS),
    }


@app.post("/api/contacts")
def post_contact(body: ContactIn):
    """Manually log a contact event. Does not send mail or apply."""
    dt = _parse_dt(body.occurred_at or "")
    if not dt:
        # Date-only from the details form is midnight local, stored as date at noon UTC-ish via timezone.
        from datetime import datetime, timezone
        raw = (body.occurred_at or "").strip()
        if len(raw) == 10:
            try:
                dt = datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)
            except ValueError:
                dt = None
    if not dt:
        raise HTTPException(400, "A real date is required (YYYY-MM-DD).")
    try:
        ev = add_manual_event(
            _c(),
            job_id=body.job_id,
            company=body.company,
            occurred_at=dt,
            channel=body.channel,
            note=body.note or "",
            link=body.link,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "event": serialize_event(ev)}


@app.post("/api/contacts/delete")
def post_delete_contact(body: dict):
    """Remove a manual contact event only. Auto-detected mail events stay."""
    event_id = body.get("id") if isinstance(body, dict) else None
    try:
        event_id = int(event_id)
    except (TypeError, ValueError):
        raise HTTPException(400, "id is required")
    if not delete_manual_event(_c(), event_id):
        raise HTTPException(404, "Manual event not found")
    return {"ok": True}


@app.post("/api/contacts/sync")
def post_sync_contacts():
    """Re-scan local sent-mail fixtures (read-only). Does not send or fetch live mail."""
    cfg = get_config()
    stats = sync_sent_mail(_c(), cfg.fixtures_dir)
    return {"ok": True, **stats}


@app.get("/api/company-card")
def get_company_card(company: str):
    """Sourced company card from stored profiles, jobs, and contacts. Does not invent or auto-research."""
    if not (company or "").strip():
        raise HTTPException(400, "company is required")
    c = _c()
    card = build_company_card(c, company, get_config().fixtures_dir)
    try:
        c.commit()
    except Exception:
        pass
    return card


class CompanyLookupIn(BaseModel):
    company: str


@app.post("/api/company-card")
def post_company_card(body: CompanyLookupIn):
    """User-initiated look-up: research public pages, then rebuild the sourced card. Does not invent."""
    name = (body.company or "").strip()
    if not name:
        raise HTTPException(400, "company is required")
    from .coach import research_company
    cfg = get_config()
    c = _c()
    try:
        research_company(c, name, cfg)
    except Exception as e:
        # Still return whatever is already stored.
        card = build_company_card(c, name, cfg.fixtures_dir)
        try:
            c.commit()
        except Exception:
            pass
        return {"ok": False, "error": str(e), **card}
    card = build_company_card(c, name, cfg.fixtures_dir)
    try:
        c.commit()
    except Exception:
        pass
    return {"ok": True, **card}

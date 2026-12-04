"""Fit score 0-100 against her resume + builds, with citations.

  40% skill coverage  (JD tools: HAVE=1, PARTIAL=0.5, GAP=0; core AI/Python tools weigh 1.5x)
  30% semantic match  (local bge embedding: JD vs best 3 resume/build lines)
  20% title/track fit (A: AI eng / LLM / agentic / FDE / AI automation; B: Geneva/APX/Addepar + automation)
  10% pay             (>=1.25x annual floor or >=1.3x hourly floor = 1, meets floor = .8, not listed = .5)
  minus penalties     (clearance, junior/intern, PhD required, 'listing only' confidence haircut)

Every matched tool cites a resume/build line [R#] and the JD snippet; every GAP cites the JD snippet.
An optional LLM rationale (Gemini by default) may only cite [R#] ids that exist; uncited claims are dropped.
"""
import json, re
import numpy as np
from pathlib import Path
from langsmith import traceable
from .skills import TAXONOMY, extract_skills, _COMPILED
from .enhance import watchlist_boost, DEFAULT_WEIGHTS
from .embed import embed_passages, embed_query
from .tracing import job_inputs

CORE = {"LLMs / GenAI", "RAG", "Agentic / multi-agent", "LangGraph", "LangChain", "Python", "Evals", "MCP", "Prompt / context eng."}
W = {"skills": 0.40, "semantic": 0.30, "title": 0.20, "pay": 0.10}

def pay_score(job, cfg):
    """Same floors as the filter: hourly vs min_hourly, salary vs min_annual.
    1.0 if well above the floor (~30% above the hourly floor, or 1.25x the annual floor), 0.8 if it meets the floor, 0.5 if unlisted, 0 if below."""
    if job.get("pay_max") is None:
        return 0.5
    if job.get("pay_unit") == "hour":
        v = float(job["pay_max"])
        generous = max(cfg.min_hourly * 1.3, cfg.min_hourly + 15)  # e.g. $65 when the floor is $50
        return 1.0 if v >= generous else 0.8 if v >= cfg.min_hourly else 0.0
    pa = float(job.get("pay_annual") or job["pay_max"])
    return 1.0 if pa >= cfg.min_annual * 1.25 else 0.8 if pa >= cfg.min_annual else 0.0


STAFFING_NAME = re.compile(r"\b(staffing|recruit(?:ing|ment|ers)?|talent|consult(?:ing|ancy|ants)|infotech|soft(?:ware)? (?:llc|inc)|"
                           r"tech(?:nologies)? (?:llc|inc)|systems (?:llc|inc)|solutions (?:llc|inc)|global services|it services|"
                           r"beacon hill|evolutyz|select minds|altitude technology|imr soft|next step systems|xylo|nityo|techn?ipros|"
                           r"(?:pro|exec|talent|tech|it|job|people)search|search (?:solutions|group|partners)|cybercoders|insight global|teksystems|randstad|robert half|kforce|apex systems|motion recruitment)\b", re.I)
STAFFING_TEXT = re.compile(r"\b(our client|end client|c2c|corp[- ]to[- ]corp|w2 only|on w2|implementation partner|"
                           r"on behalf of (?:our|a) client|for one of our clients|contract[- ]to[- ]hire|h1b|visa (?:independent|sponsorship not))\b", re.I)


def staffing_guess(job, profile_flag=None):
    """True/False/None. Company profile wins; else name / posting cues typical of agency or vendor listings."""
    if profile_flag:
        return True
    name = job.get("company") or ""
    text = (job.get("description") or "")[:6000]
    if STAFFING_NAME.search(name):
        return True
    if len(STAFFING_TEXT.findall(text)) >= 2 or (job.get("employment") == "contract" and STAFFING_TEXT.search(text)):
        return True
    return False if profile_flag is False else None


def _age_days(job, now=None):
    from datetime import datetime, timezone, date
    pa = job.get("posted_at")
    if not pa:
        return None
    if isinstance(pa, str):
        try:
            pa = datetime.fromisoformat(pa[:19].replace("Z", "")) if "T" in pa else datetime.fromisoformat(pa[:10])
        except ValueError:
            return None
    if isinstance(pa, date) and not isinstance(pa, datetime):
        pa = datetime(pa.year, pa.month, pa.day)
    if pa.tzinfo is None:
        pa = pa.replace(tzinfo=timezone.utc)
    return max(0, ((now or datetime.now(timezone.utc)) - pa).days)


def rank_adjustments(job, cfg, is_staffing=None):
    """Ranking tweaks applied after the 0-100 fit (shown in the Fit tab):
    direct employers above staffing agencies, stale posts down, unknown remote slightly down,
    and an optional ideal hourly rate (IDEAL_HOURLY) slightly up. Returns [{why, points}] where points > 0 subtract."""
    adj = []
    staff = staffing_guess(job, is_staffing)
    if staff:
        adj.append({"why": "staffing agency / vendor listing (direct employers rank first)", "points": 7, "code": "staffing"})
    age = _age_days(job)
    if age is not None:
        if age > 90:
            adj.append({"why": f"posted {age} days ago: probably closed", "points": 10, "code": "stale"})
        elif age > 60:
            adj.append({"why": f"posted {age} days ago: may be closed", "points": 6, "code": "stale"})
        elif age > 30:
            adj.append({"why": f"posted {age} days ago", "points": 2, "code": "aging"})
    if (job.get("remote_scope") or "unknown") == "unknown":
        adj.append({"why": "remote not stated: check location", "points": 3, "code": "remote_unknown"})
    if job.get("pay_unit") == "hour" and job.get("pay_max") is not None and getattr(cfg, "ideal_hourly", None) and float(job["pay_max"]) >= cfg.ideal_hourly:
        pts = -4 if job.get("employment") in ("part_time", "contract") else -2
        adj.append({"why": "At or above your ideal hourly rate" + (" and part-time/contract" if pts == -4 else ""), "points": pts, "code": "ideal_rate"})
    return adj, staff, age


def retotal(fit, job, cfg, is_staffing=None):
    """Recompute the 0-100 total after a settings change (pay component may move; others stay)."""
    comps = dict((fit or {}).get("components") or {})
    if "skills" not in comps:
        return (fit or {}), None
    pay_s = pay_score(job, cfg)
    comps["pay"] = pay_s
    weights = getattr(cfg, "rank_weights", None) or (fit or {}).get("weights") or W
    raw = 100 * (weights["skills"] * comps["skills"] + weights["semantic"] * comps["semantic"]
                 + weights["title"] * comps["title"] + weights["pay"] * pay_s)
    penalties = sum(p["points"] for p in (fit or {}).get("penalties") or [])
    boost, hit = watchlist_boost(job.get("company"), getattr(cfg, "watchlist", ()))
    adj, staff, age = rank_adjustments(job, cfg, is_staffing)
    base = round(max(0.0, min(100.0, raw - penalties + boost)), 1)
    total = round(max(0.0, min(100.0, base - sum(a["points"] for a in adj))), 1)
    out = dict(fit)
    out["base_total"] = base
    out["adjustments"] = adj
    out["staffing"] = staff
    out["age_days"] = age
    out["components"] = comps
    out["weights"] = weights
    out["watchlist"] = {"term": hit, "boost": boost} if hit else None
    return out, total


def load_profile_lines(cfg):
    lines = []
    for kind, fn in (("resume", "resume.txt"), ("build", "builds.txt")):
        p = Path(cfg.profile_dir) / fn
        if not p.exists():
            continue
        for i, raw in enumerate(p.read_text().splitlines(), 1):
            t = re.sub(r"\s+", " ", raw.replace("•", " ")).strip()
            if len(t) >= 40 and not re.search(r"@|linkedin\.com|vercel\.app|Page \d", t):
                lines.append({"kind": kind, "line_no": i, "text": t})
    return lines


def index_profile(conn, cfg):
    lines = load_profile_lines(cfg)
    vecs = embed_passages([l["text"] for l in lines], cfg.embed_model)
    conn.execute("TRUNCATE profile_chunks")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO profile_chunks (kind, line_no, text, embedding) VALUES (%s,%s,%s,%s)",
                        [(l["kind"], l["line_no"], l["text"], v) for l, v in zip(lines, vecs)])
    return len(lines)


def profile(conn):
    rows = conn.execute("SELECT id, kind, line_no, text, embedding FROM profile_chunks ORDER BY id").fetchall()
    for i, r in enumerate(rows, 1):
        r["rid"] = f"R{i}"
        e = r["embedding"]
        r["embedding"] = np.asarray(e.to_numpy() if hasattr(e, "to_numpy") else e, dtype=np.float32)
    return rows


def _evidence(skill, prof):
    rx = _COMPILED[skill]
    hits = [p for p in prof if rx.search(p["text"])]
    # prefer build lines for tools she built recently, else resume
    hits.sort(key=lambda p: (p["kind"] != "build" if skill in CORE else p["kind"] != "resume"))
    return hits[:1]


def job_text(job):
    return f"{job['title']}\n{job.get('company') or ''}\n{job.get('description') or ''}"


def _score_outputs(outputs):
    """Record the numeric score only — not resume cites or JD snippets."""
    if isinstance(outputs, tuple) and outputs:
        fit = outputs[1] if len(outputs) > 1 and isinstance(outputs[1], dict) else {}
        return {
            "fit_score": outputs[0],
            "components": fit.get("components"),
            "n_tools": fit.get("n_tools"),
            "have": fit.get("have"),
            "partial": fit.get("partial"),
            "gap": fit.get("gap"),
        }
    return {}


@traceable(name="score_job", run_type="chain", process_inputs=job_inputs, process_outputs=_score_outputs)
def score_job(job, prof, cfg, jd_vec=None):
    text = job_text(job)
    found = extract_skills(text)
    matched, gaps, num, den = [], [], 0.0, 0.0
    for skill, snippet in found.items():
        st = TAXONOMY[skill][0]
        w = 1.5 if skill in CORE else 1.0
        den += w
        num += w * {"HAVE": 1.0, "PARTIAL": 0.5, "GAP": 0.0}[st]
        if st == "GAP":
            gaps.append({"skill": skill, "jd": snippet})
        else:
            ev = _evidence(skill, prof)
            matched.append({"skill": skill, "status": st, "jd": snippet,
                            "cite": [{"rid": e["rid"], "kind": e["kind"], "line": e["line_no"], "text": e["text"][:220]} for e in ev]})
    # Bayesian shrink toward 0.5 so a 2-tool title-only listing cannot score like a full JD
    cov = (num + 0.5 * 3) / (den + 3)
    # semantic
    if jd_vec is None:
        jd_vec = embed_query(text[:2500], cfg.embed_model)
    P = np.stack([p["embedding"] for p in prof])
    sims = P @ jd_vec / (np.linalg.norm(P, axis=1) * np.linalg.norm(jd_vec) + 1e-9)
    top = np.argsort(-sims)[:3]
    sem_raw = float(np.mean(sims[top]))
    sem = float(np.clip((sem_raw - 0.55) / 0.30, 0, 1))
    semantic_cites = [{"rid": prof[i]["rid"], "kind": prof[i]["kind"], "line": prof[i]["line_no"], "text": prof[i]["text"][:220],
                       "sim": round(float(sims[i]), 3)} for i in top]
    # title / track
    t = job["title"].lower()
    track = job.get("track") or "none"
    if track in ("A", "A+B"):
        strong = re.search(r"\b(ai|llm|genai|gen ai|agentic|forward deploy(?:ed|ment)|fde|applied ai|ai automation|ai solutions)\b", t)
        solutions = re.search(r"\b(solutions? (?:engineer|architect|consultant)|sales engineer|customer engineer|architect)\b", t)
        title_s = 1.0 if strong else 0.85 if solutions else 0.7
        if re.search(r"\b(test|qa|quality|sdet|security|appsec|app sec|sales(?! engineer)|support)\b", t):
            title_s -= 0.4          # adjacent role family, not her target
    elif track == "B":
        title_s = 0.9 if re.search(r"engineer|developer|automation|architect|implementation|integration", t) else 0.6
    else:
        title_s = 0.3 if re.search(r"engineer|developer", t) else 0.0
    # pay
    pay_s = pay_score(job, cfg)
    penalties = []
    if re.search(r"\b(security clearance|ts/sci|top secret|secret clearance|active clearance|public trust)\b", text + " " + t, re.I):
        penalties.append(("clearance required", 25))
    if re.search(r"\b(intern|junior|entry[- ]level|new grad)\b", t):
        penalties.append(("junior level", 15))
    if re.search(r"ph\.?d\.? (?:is )?required|requires? a ph\.?d", text, re.I):
        penalties.append(("PhD required", 10))
    if len(job.get("description") or "") < 400:
        penalties.append(("listing only (no full JD yet)", 5))
    weights = (getattr(cfg, "rank_weights", None) or W)
    raw = 100 * (weights["skills"] * cov + weights["semantic"] * sem + weights["title"] * title_s + weights["pay"] * pay_s)
    boost, hit = watchlist_boost(job.get("company"), getattr(cfg, "watchlist", ()))
    total = max(0.0, min(100.0, raw - sum(p for _, p in penalties) + boost))
    return round(total, 1), {
        "components": {"skills": round(cov, 3), "semantic": round(sem, 3), "semantic_raw": round(sem_raw, 3),
                       "title": title_s, "pay": pay_s},
        "weights": weights, "penalties": [{"why": w, "points": p} for w, p in penalties],
        "watchlist": {"term": hit, "boost": boost} if hit else None,
        "matched": matched, "gaps": gaps, "semantic_cites": semantic_cites,
        "n_tools": len(found), "have": sum(1 for m in matched if m["status"] == "HAVE"),
        "partial": sum(1 for m in matched if m["status"] == "PARTIAL"), "gap": len(gaps),
    }


RATIONALE_SYSTEM = """You help the owner decide which jobs to pursue. You only rank and explain; you never apply, email, or contact anyone.
Use ONLY the job text and the numbered resume/build lines given. Cite resume/build lines as [R#] after each claim about her.
Return JSON: {"verdict": "strong|possible|weak", "why": "2-3 sentences with [R#] cites", "talking_points": ["...[R#]", "...[R#]"], "risks": ["short gap or concern from the JD"]}.
No phone numbers. No invented facts, employers, or numbers. Do not upgrade a local prototype to "production" and do not claim cloud use that the lines mark as untested."""


def _rank_outputs(outputs):
    scores = [item[0] for item in (outputs or []) if isinstance(item, tuple) and item]
    return {
        "n": len(outputs or []),
        "max": max(scores) if scores else None,
        "min": min(scores) if scores else None,
    }


@traceable(name="rank_jobs", run_type="chain", process_inputs=job_inputs, process_outputs=_rank_outputs)
def rank_jobs(jobs, prof, cfg, vecs=None):
    """Score a batch of jobs. Each job is a child score_job run."""
    out = []
    for i, job in enumerate(jobs or []):
        vec = None if vecs is None else vecs[i]
        out.append(score_job(job, prof, cfg, jd_vec=vec))
    return out


def _rationale_outputs(outputs):
    if not isinstance(outputs, dict):
        return {"ok": bool(outputs)}
    return {
        "verdict": outputs.get("verdict"),
        "grounded": outputs.get("grounded"),
        "provider": outputs.get("provider"),
        "model": outputs.get("model"),
    }


@traceable(name="rationale", run_type="chain", process_inputs=job_inputs, process_outputs=_rationale_outputs)
def rationale(job, fit, prof, cfg):
    from . import llm
    lines = {c["rid"]: c["text"] for m in fit["matched"] for c in m["cite"]}
    lines.update({c["rid"]: c["text"] for c in fit["semantic_cites"]})
    user = (f"JOB: {job['title']} at {job.get('company')}\nLocation: {job.get('location')} | pay: {job.get('pay_text_short') or 'not listed'}\n"
            f"JD (truncated):\n{(job.get('description') or '')[:3500]}\n\nTool match: HAVE {[m['skill'] for m in fit['matched'] if m['status']=='HAVE']}; "
            f"PARTIAL {[m['skill'] for m in fit['matched'] if m['status']=='PARTIAL']}; GAP {[g['skill'] for g in fit['gaps']]}\n\n"
            "Resume/build lines:\n" + "\n".join(f"[{k}] {v}" for k, v in lines.items()))
    out, meta = llm.chat_json(cfg, RATIONALE_SYSTEM, user, purpose="rationale")
    # guardrail: drop citations that do not exist; flag uncited "why"
    valid = set(lines)
    def clean(s):
        s = s or ""
        bad = []
        def fix(m):
            ids = re.findall(r"R\d+", m.group(0))
            bad.extend(i for i in ids if i not in valid)
            ok = [i for i in ids if i in valid]
            return "".join(f"[{i}]" for i in ok)
        s = re.sub(r"\[(?:R\d+[,;\s]*)+\]", fix, s)
        return s, bad
    why, bad1 = clean(out.get("why", ""))
    tps = []
    bad = list(bad1)
    for tp in out.get("talking_points", [])[:4]:
        c, b = clean(tp)
        bad += b
        if re.search(r"\[R\d+\]", c):
            tps.append(c)
    return {"verdict": out.get("verdict"), "why": why, "talking_points": tps, "risks": out.get("risks", [])[:4],
            "cited": sorted(set(re.findall(r"R\d+", why + " ".join(tps)))), "invalid_cites_removed": bad,
            "grounded": bool(re.search(r"\[R\d+\]", why)), "model": meta["model"], "provider": meta["provider"],
            "fallback_reason": meta["fallback_reason"], "usage": meta["usage"]}

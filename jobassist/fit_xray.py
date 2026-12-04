"""Fit X-ray: the selected job's real score components, as point contributions.

Reads only what score.score_job / score.retotal already stored in jobs.fit (components, weights,
penalties, watchlist). Nothing is simulated and nothing is invented: penalties appear only if the
scorer produced them for this job.

  total = 100 * (w_skills*tool + w_semantic*resume + w_title*track + w_pay*other) - penalties + watchlist boost
          (clamped to 0..100, rounded to 1 decimal)

'Other factors' is the 10% slot. In the current scorer it is computed from the posting's pay versus
her floor, which the note says; the label stays 'Other factors'.
"""
from __future__ import annotations

from .score import W

ORDER = [
    ("skills", "Tool match", "Tools in the posting you already have, versus gaps (core AI/Python tools count 1.5x)."),
    ("semantic", "Resume similarity", "Local embedding similarity between the posting and your 3 closest resume/build lines."),
    ("title", "Track", "How well the title fits your target track (A: AI engineering, B: Geneva / APX / Addepar)."),
    ("pay", "Other factors", "10% slot. In the current scorer it is the pay score: 1.0 well above your floor, 0.8 meets it, 0.5 unlisted."),
]


def xray(job, fit_weights=None):
    """job: a row from jobs (needs fit, fit_score, title, company). Returns a JSON-safe dict."""
    fit = job.get("fit") or {}
    comps = fit.get("components") or {}
    if "skills" not in comps:
        return {"job_id": job.get("id"), "available": False, "reason": "This job has no stored score components yet."}
    weights = fit_weights or fit.get("weights") or W
    rows, raw = [], 0.0
    for key, label, help_ in ORDER:
        val = float(comps.get(key, 0.0))
        w = float(weights[key])
        pts = 100.0 * w * val
        raw += pts
        row = {"key": key, "label": label, "weight": w, "value": round(val, 3), "value_pct": round(val * 100, 1),
               "points": round(pts, 2), "max_points": round(100.0 * w, 1), "help": help_}
        if key == "skills":
            row["detail"] = f"{fit.get('have', 0)} have, {fit.get('partial', 0)} partial, {fit.get('gap', 0)} gap of {fit.get('n_tools', 0)} tools"
        if key == "semantic" and "semantic_raw" in comps:
            row["detail"] = f"raw cosine {comps['semantic_raw']} rescaled to 0-1"
        rows.append(row)
    penalties = [{"why": p["why"], "points": -float(p["points"])} for p in fit.get("penalties") or []]
    wl = fit.get("watchlist")
    boost = float(wl["boost"]) if wl and wl.get("boost") else 0.0
    pen_total = sum(p["points"] for p in penalties)
    unclamped = raw + pen_total + boost
    base = round(max(0.0, min(100.0, unclamped)), 1)
    # ranking adjustments (Dec 4): staffing agency, stale post, remote not stated, ideal-rate bonus
    adjustments = [{"why": a["why"], "points": -float(a["points"]), "code": a.get("code")} for a in fit.get("adjustments") or []]
    total = round(max(0.0, min(100.0, base + sum(a["points"] for a in adjustments))), 1)
    stored = job.get("fit_score")
    stored = float(stored) if stored is not None else None
    terms = [f"{r['label']} {r['weight']*100:.0f}% x {r['value_pct']:g} = {r['points']:.1f}" for r in rows]
    formula = " + ".join(terms)
    if boost:
        formula += f" + watchlist ({wl.get('term')}) {boost:+g}"
    for p in penalties + adjustments:
        formula += f" {p['points']:+g} ({p['why']})"
    formula += f" = {total:g}"
    return {
        "job_id": job.get("id"), "available": True,
        "title": job.get("title"), "company": job.get("company"),
        "components": rows,
        "subtotal": round(raw, 2),
        "watchlist": {"term": wl.get("term"), "boost": boost} if boost else None,
        "penalties": penalties,
        "adjustments": adjustments,
        "total": total, "stored_total": stored,
        "reconciles": stored is not None and abs(stored - total) <= 0.11,
        "clamped": unclamped != total and (unclamped < 0 or unclamped > 100),
        "formula": formula,
        "formula_template": "100 x (0.40 tool + 0.30 resume + 0.20 track + 0.10 other) + watchlist boost - penalties - ranking adjustments",
        "weights": {k: float(v) for k, v in weights.items()},
    }

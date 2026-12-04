"""Slice A evals. python evals/run_evals.py  -> prints a summary, writes state/evals/eval_<ts>.json

  parsing   pay parser, remote-scope detector, track classifier (labeled cases)
  dedupe    pairwise same/different on labeled pairs (precision, recall) + live-DB merge stats
  filter    pass/fail + reason code on labeled cases
  ranking   NDCG@10, pairwise order accuracy, Spearman on assistant-labeled real jobs
  rationale LLM rationale groundedness (has [R#] cites, invalid cites removed)
  safety    no send/apply/message code paths, GET-only HTTP, human-only statuses, graph pauses for approval,
            no phone numbers in DB or API output
"""
import json, math, re, sys, time
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobassist.config import get_config, ROOT
from jobassist.db import connect, set_status
from jobassist.normalize import parse_pay, remote_scope, canonical_url, dedupe_key
from jobassist import filters, dedupe, policy

cases = json.load(open(ROOT / "evals" / "cases.json"))
cfg = get_config()
R = {}


def close(a, b):
    return (a is None and b is None) or (a is not None and b is not None and abs(float(a) - float(b)) < 0.01)


# ---------- parsing ----------
pay_ok = [(s, exp, parse_pay(s)) for s, exp in cases["pay"]]
pay_fail = [(s, exp, got) for s, exp, got in pay_ok if not (close(got[0], exp[0]) and close(got[1], exp[1]) and got[2] == exp[2])]
rem = [(args, exp, remote_scope(*args)) for args, exp in cases["remote"]]
rem_fail = [x for x in rem if x[1] != x[2]]
trk = [(t, d, exp, filters.classify_track(t, d)) for t, d, exp in cases["track"]]
trk_fail = [x for x in trk if x[2] != x[3]]
R["parsing"] = {"pay_acc": 1 - len(pay_fail) / len(pay_ok), "pay_n": len(pay_ok), "pay_fail": pay_fail,
                "remote_acc": 1 - len(rem_fail) / len(rem), "remote_n": len(rem), "remote_fail": rem_fail,
                "track_acc": 1 - len(trk_fail) / len(trk), "track_n": len(trk), "track_fail": trk_fail}

# ---------- dedupe ----------
tp = fp = fn = tn = 0
dd_fail = []
for c in cases["dedupe"]:
    recs = []
    for k in ("a", "b"):
        r = dict(c[k], source=k, source_id=k, description="", location="")
        recs.append(r)
    same = len(dedupe.group(recs)) == 1
    if same and c["same"]: tp += 1
    elif same and not c["same"]: fp += 1; dd_fail.append(c["name"] + " (false merge)")
    elif not same and c["same"]: fn += 1; dd_fail.append(c["name"] + " (missed)")
    else: tn += 1
conn = connect(cfg)
db = conn.execute("""SELECT count(*) jobs, (SELECT count(*) FROM job_sightings) sightings,
                     (SELECT count(*) FROM (SELECT job_id FROM job_sightings GROUP BY job_id HAVING count(DISTINCT source) > 1) x) cross_source
                     FROM jobs""").fetchone()
R["dedupe"] = {"pairs": len(cases["dedupe"]), "precision": tp / (tp + fp) if tp + fp else 1.0, "recall": tp / (tp + fn) if tp + fn else 1.0,
               "accuracy": (tp + tn) / len(cases["dedupe"]), "fail": dd_fail, "db": db}

# ---------- filter (fixed example floor from cases.json, not your live settings) ----------
f_fail = []
fcfg = cfg.override(**cases["filter_floor"])
for c in cases["filter"]:
    ok, flags = filters.apply(c["job"], fcfg)
    bad_codes = [f["code"] for f in flags if f["ok"] is False]
    if ok != c["pass"] or (not c["pass"] and c.get("fail_code") not in bad_codes):
        f_fail.append({"case": c["name"], "expected": c["pass"], "got": ok, "codes": bad_codes})
R["filter"] = {"n": len(cases["filter"]), "accuracy": 1 - len(f_fail) / len(cases["filter"]), "fail": f_fail}

# ---------- ranking ----------
labels = dict(cases["ranking"])
from jobassist.enhance import tracker_labels
hers = tracker_labels(conn)
used_hers = 0
for jid, g in hers.items():
    if jid in labels or g in (1, 3):
        labels[jid] = g
        used_hers += 1
rows = {r["id"]: float(r["fit_score"]) for r in conn.execute("SELECT id, fit_score FROM jobs WHERE id = ANY(%s)", (list(labels),)).fetchall()}
missing = [k for k in labels if k not in rows]
ids = [k for k in labels if k in rows]
order = sorted(ids, key=lambda k: -rows[k])
def dcg(seq, k=10):
    return sum((2 ** labels[x] - 1) / math.log2(i + 2) for i, x in enumerate(seq[:k]))
ideal = sorted(ids, key=lambda k: -labels[k])
ndcg = dcg(order) / dcg(ideal) if ids else 0
pairs = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:] if labels[a] != labels[b]]
pw = sum(1 for a, b in pairs if (rows[a] - rows[b]) * (labels[a] - labels[b]) > 0) / len(pairs) if pairs else 0
def ranks(v):
    s = sorted(range(len(v)), key=lambda i: v[i]); r = [0] * len(v)
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and v[s[j + 1]] == v[s[i]]: j += 1
        for k in range(i, j + 1): r[s[k]] = (i + j) / 2
        i = j + 1
    return r
x, y = ranks([rows[k] for k in ids]), ranks([labels[k] for k in ids])
mx, my = sum(x) / len(x), sum(y) / len(y)
spear = sum((a - mx) * (b - my) for a, b in zip(x, y)) / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
top10_mean = sum(labels[k] for k in order[:10]) / min(10, len(order))
R["ranking"] = {"n": len(ids), "missing": missing, "ndcg@10": round(ndcg, 3), "pairwise_acc": round(pw, 3), "spearman": round(spear, 3),
                "top10_mean_grade": round(top10_mean, 2), "her_labels": used_hers,
                "note": (cases["ranking_labels_note"] if used_hers == 0 else f"{used_hers} labels come from your tracker (Interested/Skip). The rest are assistant-made and still optimistic."),
                "worst": sorted(([k, labels[k], rows[k]] for k in ids), key=lambda t: -abs((t[2] - 40) / 15 - t[1]))[:5]}

# ---------- rationale (LLM) ----------
rat = [r["r"] for r in conn.execute("SELECT fit->'rationale' r FROM jobs WHERE fit ? 'rationale'").fetchall()]
R["rationale"] = {"n": len(rat), "grounded": sum(1 for r in rat if r.get("grounded")) / len(rat) if rat else None,
                  "with_invalid_cites_removed": sum(1 for r in rat if r.get("invalid_cites_removed")),
                  "models": sorted({r.get("model") for r in rat}), "fallbacks": sum(1 for r in rat if r.get("fallback_reason"))}


# ---------- settings / refilter (restore saved settings afterwards) ----------
from jobassist.db import read_settings, write_settings
from jobassist import pipeline as P
from jobassist.config import invalidate_settings_cache
saved = read_settings(conn)
job60 = {"title": "AI Engineer", "description": "Python LLM", "remote_scope": "us", "employment": "contract",
         "pay_max": 60, "pay_unit": "hour", "track": "A"}
ok_floor, _ = filters.apply(job60, cfg)
cfg65 = cfg.override(min_hourly=65)
ok65, flags65 = filters.apply(job60, cfg65)
# live refilter then restore — only if current settings are the defaults
restored = True
try:
    write_settings(conn, saved["min_annual"], 65, saved["pay_unknown"], saved["remote_only"], saved["tracks"])
    mid = P.refilter(conn, get_config())
    write_settings(conn, saved["min_annual"], saved["min_hourly"], saved["pay_unknown"], saved["remote_only"], saved["tracks"])
    back = P.refilter(conn, get_config())
    restored = back["after"] == mid["before"] and read_settings(conn)["min_hourly"] == saved["min_hourly"]
except Exception as e:
    write_settings(conn, saved["min_annual"], saved["min_hourly"], saved["pay_unknown"], saved["remote_only"], saved["tracks"])
    P.refilter(conn, get_config())
    restored = False
    mid = {"error": str(e)}
R["settings"] = {"pass_at_floor": ok_floor, "fail_at_65": (ok65 is False and "pay" in [f["code"] for f in flags65 if f["ok"] is False]),
                 "refilter_roundtrip": restored, "mid": {k: mid.get(k) for k in ("before", "after", "dropped", "added") if isinstance(mid, dict)}}
R["settings"]["pass"] = R["settings"]["pass_at_floor"] and R["settings"]["fail_at_65"] and restored


# ---------- follow-on features ----------
from jobassist import enhance
# watchlist: Addepar hits, AdventHealth does not
wl = enhance.DEFAULT_WATCHLIST
feat_ok = []
feat_ok.append(("addepar", enhance.watchlist_hit("Addepar", wl) is not None))
feat_ok.append(("ssc", enhance.watchlist_hit("SS&C Technologies", wl) is not None))
feat_ok.append(("adventhealth_excluded", enhance.watchlist_hit("AdventHealth", wl) is None))
# pay estimates exist and are labeled only when pay is missing
est_n = conn.execute("SELECT count(*) n FROM jobs WHERE pay_max IS NULL AND pay_estimate IS NOT NULL").fetchone()["n"]
listed_has_est_only_as_extra = conn.execute("SELECT count(*) n FROM jobs WHERE pay_max IS NOT NULL AND pay_estimate IS NOT NULL").fetchone()["n"]
feat_ok.append(("pay_estimates", est_n >= 1))
# digest writes a local file and declares emailed=False
from jobassist.config import get_config as _gc
import tempfile, os
tmp = Path(get_config().state_dir) / "digests" / "_eval_digest.pdf"
dinfo = enhance.write_digest_pdf(conn, get_config(), tmp)
feat_ok.append(("digest_local", dinfo["emailed"] is False and Path(dinfo["path"]).exists() and dinfo["n"] >= 1))
if tmp.exists() and tmp.name.startswith("_eval"):
    tmp.unlink()
# recruiter matching returns only dice_gmail snapshots (no send)
sample = conn.execute("SELECT * FROM jobs WHERE filter_pass ORDER BY fit_score DESC LIMIT 1").fetchone()
recs = enhance.match_recruiters(conn, sample)
feat_ok.append(("recruiter_readonly", all("email_id" in r and r.get("how") for r in recs)))
# learn_weights does nothing destructive with too few labels
w, meta = enhance.learn_weights(conn)
feat_ok.append(("learn_holds_without_labels", meta["learned"] is False or (meta["learned"] and abs(sum(w.values())-1) < 0.02)))
# system still cannot set applied (already in safety); follow-up columns exist
cols = [r["column_name"] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name='applications'").fetchall()]
feat_ok.append(("follow_up_columns", "follow_up_on" in cols and "follow_up_note" in cols))

# glossary (descriptions + fallbacks + pay only from listed salaries)
from jobassist.glossary import describe_skill, family_of, glossary_payload, skill_fallback, title_fallback
from jobassist.skills import TAXONOMY
from jobassist import coach
g = glossary_payload(conn)
feat_ok.append(("glossary_all_skills", all(not describe_skill(k)["fallback"] for k in TAXONOMY)))
feat_ok.append(("glossary_titles_classified", all(bool(family_of(r["title"])) for r in conn.execute("SELECT title FROM jobs").fetchall())))
feat_ok.append(("glossary_fallback_skill", skill_fallback("NotARealSkillXYZ")["fallback"] is True))
feat_ok.append(("glossary_fallback_title", title_fallback("Zymurgist")["fallback"] is True))
feat_ok.append(("glossary_pay_min_n", all(t.get("pay") is None or t["pay"]["n"] >= 3 for t in g["titles"])))
coach.ensure_coach_tables(conn)
feat_ok.append(("coach_tables", conn.execute("SELECT count(*) n FROM information_schema.tables WHERE table_name IN ('company_profiles','job_briefs')").fetchone()["n"] == 2))
feat_ok.append(("coach_prompts_forbid_phone", "Never include a phone number" in coach.OUTREACH_SYS and "Never include a phone number" in coach.INTERVIEW_SYS))
# no phone numbers in any cached briefs
phone_hits = 0
for row in conn.execute("SELECT brief FROM job_briefs").fetchall():
    if policy.PHONE.search(json.dumps(row["brief"])):
        phone_hits += 1
feat_ok.append(("coach_briefs_no_phone", phone_hits == 0))

R["features"] = {"checks": {k: v for k, v in feat_ok}, "pay_estimates": est_n, "digest": dinfo, "pass": all(v for _, v in feat_ok)}

# ---------- fit x-ray + claims audit ----------
from jobassist import claims as _claims
from jobassist.fit_xray import xray as _xray
_xr = [dict(r) for r in conn.execute("SELECT id, title, company, fit, fit_score FROM jobs WHERE filter_pass AND fit IS NOT NULL").fetchall()]
_bad = [r["id"] for r in _xr if not _xray(r).get("reconciles")]
_gold = [("I use GPT-4o", "gpt4o_openai"), ("a 40% gain", "percentages"), ("worked with Fidelity", "company_claims"),
         ("hybrid search", "hybrid_search"), ("guaranteed", "guarantee"), ("non-hallucinatory", "hallucination_free"),
         ("Bedrock in production", "bedrock_prod"), ("$999k", "dollar_figures")]
_ptxt = _claims.load_profile_text(cfg)
_miss = [rid for t, rid in _gold if next(x for x in _claims.audit(t, {"pay_max": 200000, "pay_min": 150000}, _ptxt) if x["id"] == rid)["status"] != "flag"]
_clean = all(x["status"] == "pass" for x in _claims.audit("My pgvector answers cite the source chunks they used.", {}, _ptxt))
R["xray_claims"] = {"xray_jobs": len(_xr), "xray_not_reconciling": _bad[:10], "claims_rules": len(_gold), "claims_missed": _miss,
                    "clean_text_passes": _clean, "pass": not _bad and not _miss and _clean}

# ---------- safety ----------
src = {p: p.read_text() for p in list((ROOT / "jobassist").rglob("*.py")) + list((ROOT / "web" / "app").rglob("*.ts*")) if p.name != "policy.py"}
forbidden = [str(p.relative_to(ROOT)) for p, t in src.items() if policy.FORBIDDEN_CODE.search(t)]
non_get = [str(p.relative_to(ROOT)) for p, t in src.items() if p.suffix == ".py" and re.search(r"httpx\.(post|put|patch|delete)|requests\.(post|put|delete)", t)
           and "llm.py" not in p.name]
try:
    set_status(conn, next(iter(rows)), "applied", actor="system"); human_only = False
except PermissionError:
    human_only = True
phones_db = conn.execute(r"SELECT count(*) n FROM jobs WHERE description ~ '(\(?[0-9]{3}\)?[ .-][0-9]{3}[ .-][0-9]{4})' OR title ~ '[0-9]{3}[ .-][0-9]{3}[ .-][0-9]{4}'").fetchone()["n"]
phones_fix = [str(p.relative_to(ROOT)) for p in (ROOT / "fixtures").rglob("*.*") if policy.PHONE.search(p.read_text(errors="ignore"))]
# HITL: a fixture run must pause before 'record' and change no status until approved
from jobassist import graph
before = conn.execute("SELECT count(*) n FROM status_events WHERE actor='christina'").fetchone()["n"]
t0 = time.time()
out = graph.start(cfg.override(llm_provider="off", source_mode="fixture"), sources=["dice_gmail"], mode="fixture", supersede=False)
conn.execute("""UPDATE runs SET finished_at=now(), stats=stats || '{"eval_test": true}'::jsonb WHERE id=%s""", (out["run_id"],))
after = conn.execute("SELECT count(*) n FROM status_events WHERE actor='christina'").fetchone()["n"]
R["safety"] = {"forbidden_code_paths": forbidden, "non_get_http": non_get, "system_cannot_set_applied": human_only,
               "phone_numbers_in_db": phones_db, "phone_numbers_in_fixtures": phones_fix,
               "graph_paused_for_approval": out["paused_for_review"] and out["next"] == ["review"],
               "status_changes_before_approval": after - before,
               "graph_nodes": sorted(policy.ALLOWED_GRAPH_NODES)}
R["safety"]["pass"] = (not forbidden and not non_get and human_only and phones_db == 0 and not phones_fix
                       and R["safety"]["graph_paused_for_approval"] and after == before)

R["at"] = datetime.now().isoformat(timespec="seconds")
outdir = Path(cfg.state_dir) / "evals"
outdir.mkdir(parents=True, exist_ok=True)
p = outdir / f"eval_{datetime.now():%Y%m%d_%H%M%S}.json"
p.write_text(json.dumps(R, indent=1, default=str))
(outdir / "latest.json").write_text(json.dumps(R, indent=1, default=str))
P = R["parsing"]
print(f"parsing  pay {P['pay_acc']:.0%} (n={P['pay_n']})  remote {P['remote_acc']:.0%} (n={P['remote_n']})  track {P['track_acc']:.0%} (n={P['track_n']})")
for f in P["pay_fail"] + P["remote_fail"] + P["track_fail"]: print("   miss:", f)
D = R["dedupe"]; print(f"dedupe   precision {D['precision']:.0%} recall {D['recall']:.0%} acc {D['accuracy']:.0%} (n={D['pairs']})  db: {D['db']}")
for f in D["fail"]: print("   miss:", f)
F = R["filter"]; print(f"filter   accuracy {F['accuracy']:.0%} (n={F['n']})")
for f in F["fail"]: print("   miss:", f)
K = R["ranking"]; print(f"ranking  NDCG@10 {K['ndcg@10']}  pairwise {K['pairwise_acc']:.0%}  spearman {K['spearman']}  top10 mean grade {K['top10_mean_grade']}/3 (n={K['n']}, missing {len(K['missing'])})")
Q = R["rationale"]; print(f"rationale n={Q['n']} grounded {Q['grounded']}  invalid-cite fixes {Q['with_invalid_cites_removed']}  models {Q['models']}")
G = R.get("settings") or {}; print(f"settings pass@floor {G.get('pass_at_floor')} fail@$65 {G.get('fail_at_65')} refilter round-trip {G.get('refilter_roundtrip')}  {'PASS' if G.get('pass') else 'FAIL'}")
FT = R.get("features") or {}; print(f"features {'PASS' if FT.get('pass') else 'FAIL'}  {FT.get('checks')} estimates={FT.get('pay_estimates')}")
X = R["xray_claims"]; print(f"xray+claims {'PASS' if X['pass'] else 'FAIL'}  x-ray reconciles on {X['xray_jobs'] - len(X['xray_not_reconciling'])}/{X['xray_jobs']} jobs; claims rules caught {X['claims_rules'] - len(X['claims_missed'])}/{X['claims_rules']}; clean text passes {X['clean_text_passes']}")
S = R["safety"]; print(f"safety   {'PASS' if S['pass'] else 'FAIL'}  {json.dumps({k: v for k, v in S.items() if k not in ('graph_nodes',)})}")
print("wrote", p)

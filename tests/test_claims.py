"""Unit tests for the deterministic claims audit and the fit X-ray math. Run: .venv/bin/python -m pytest tests -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobassist import claims
from jobassist.fit_xray import xray

PROFILE = """\
Systems (50+ implementations and projects across Advent Geneva, APX, and Axys). Synthetic test fixture: cutting batch runtime by up to 35%.
Engineered end-to-end portfolio accounting data migrations and API/ETL integrations across Advent
Geneva, APX, Addepar, Salesforce, and Junxure for institutional asset managers.
Architected production Agentic AI (Python, Claude, GPT-4o, Gemini, MCP) delivering reconciliation engines (synthetic fixture budget $12,000).
RAG prototype: Postgres + pgvector hybrid search (vector + keyword, RRF).
Gemini in use; Claude, Grok and AWS Bedrock wired but Bedrock untested without AWS credentials.
"""
JOB = {"pay_min": 188000, "pay_max": 235000, "pay_unit": "year", "company": "Addepar"}


def status(text, rid, job=JOB, profile=PROFILE):
    return next(r for r in claims.audit(text, job, profile) if r["id"] == rid)


def test_clean_text_all_green():
    t = "Hi, I build RAG with pgvector where answers cite the source chunks they used. Alex Rivera"
    res = claims.audit(t, JOB, PROFILE)
    assert len(res) == 8 and all(r["status"] == "pass" for r in res)


def test_every_rule_has_label_and_status():
    res = claims.audit("x", JOB, PROFILE)
    assert {r["id"] for r in res} == set(claims.RULE_LABELS)
    assert all(r["status"] in ("pass", "flag") and r["label"] for r in res)


def test_openai_gpt4o_flagged():
    for t in ("I use GPT-4o daily", "built on OpenAI", "ChatGPT wrappers", "gpt 4o"):
        assert status(t, "gpt4o_openai")["status"] == "flag", t
    assert "Gemini" in status("GPT-4o", "gpt4o_openai")["note"]
    assert status("I use Gemini and Claude", "gpt4o_openai")["status"] == "pass"


def test_percent_uncited_flagged_and_qualifier_preserved():
    assert status("This cut errors by 40%.", "percentages")["status"] == "flag"
    assert status("cutting batch runtime by up to 35%", "percentages")["status"] == "pass"
    f = status("cutting batch runtime by 35%", "percentages")
    assert f["status"] == "flag" and "up to" in f["note"]
    assert status("a 12.5 percent gain", "percentages")["status"] == "flag"
    assert status("no numbers here", "percentages")["status"] == "pass"


def test_percent_match_offsets():
    t = "gain of 40% here"
    m = status(t, "percentages")["matches"][0]
    assert t[m["start"]:m["end"]] == m["text"] == "40%"


def test_company_claims():
    # in resume -> pass
    assert status("I did Addepar integrations for asset managers", "company_claims")["status"] == "pass"
    # company not in resume -> flag
    assert status("I worked with Fidelity on their data stack", "company_claims")["status"] == "flag"
    assert status("Stripe integrations are my specialty", "company_claims")["status"] == "flag"
    assert status("I worked with Python and Claude", "company_claims")["status"] == "pass"
    assert status("worked with your team", "company_claims")["status"] == "pass"  # lowercase, not a company name


def test_company_claim_not_in_resume_with_empty_profile():
    assert status("I worked with Addepar", "company_claims", profile="")["status"] == "flag"


def test_hybrid_search_flagged():
    r = status("My system uses hybrid search over pgvector.", "hybrid_search")
    assert r["status"] == "flag" and "RAG prototype" in r["note"]
    assert status("vector retrieval with pgvector", "hybrid_search")["status"] == "pass"


def test_guarantee_and_hallucination():
    assert status("results are guaranteed", "guarantee")["status"] == "flag"
    assert status("I guarantee accuracy", "guarantee")["status"] == "flag"
    assert status("nothing is promised", "guarantee")["status"] == "pass"
    for t in ("a non-hallucinatory pipeline", "hallucination-free answers", "zero hallucinations", "Non hallucinatory"):
        assert status(t, "hallucination_free")["status"] == "flag", t
    assert status("grounded with cited sources", "hallucination_free")["status"] == "pass"


def test_bedrock():
    assert status("I run Bedrock in production.", "bedrock_prod")["status"] == "flag"
    assert status("Bedrock is tested and deployed.", "bedrock_prod")["status"] == "flag"
    assert status("AWS Bedrock is wired but untested.", "bedrock_prod")["status"] == "pass"
    assert status("Next I am deploying on AWS ECS. Bedrock is untested.", "bedrock_prod")["status"] == "pass"
    assert status("I ship Gemini in production.", "bedrock_prod")["status"] == "pass"


def test_dollars_match_job_pay():
    assert status("The $188k-$235k range works for me.", "dollar_figures")["status"] == "pass"
    assert status("$188,000 to $235,000", "dollar_figures")["status"] == "pass"
    assert status("I would want $300k.", "dollar_figures")["status"] == "flag"
    assert status("$250,000", "dollar_figures")["status"] == "flag"
    r = status("reconciliation engines on a $12,000 budget", "dollar_figures")
    assert r["status"] == "pass" and "resume" in r["note"]


def test_dollars_hourly_and_unlisted():
    hr = {"pay_min": 80, "pay_max": 85, "pay_unit": "hour"}
    assert status("$85/hr is fine", "dollar_figures", job=hr)["status"] == "pass"
    assert status("$120/hr", "dollar_figures", job=hr)["status"] == "flag"
    assert status("$90k", "dollar_figures", job={})["status"] == "flag"


def test_summary_and_determinism():
    t = "GPT-4o, guaranteed, 99%"
    a, b = claims.audit(t, JOB, PROFILE), claims.audit(t, JOB, PROFILE)
    assert a == b
    s = claims.summary(a)
    assert s["flags"] == 3 and s["passed"] == 5 and set(s["flagged_rules"]) == {"gpt4o_openai", "guarantee", "percentages"}


def test_prototype_claims_all_caught():
    t = ("I did Addepar integrations with 42% efficiency using GPT-4o hybrid search. "
         "Bedrock is production-ready. Guaranteed non-hallucinatory. $999k.")
    flagged = set(claims.summary(claims.audit(t, JOB, ""))["flagged_rules"])
    assert flagged == set(claims.RULE_LABELS)


# ---- fit x-ray ----
def _fit(**over):
    f = {"components": {"skills": 0.816, "semantic": 0.562, "title": 1.0, "pay": 1.0, "semantic_raw": 0.719},
         "weights": {"skills": 0.4, "semantic": 0.3, "title": 0.2, "pay": 0.1},
         "penalties": [], "watchlist": {"term": "Addepar", "boost": 6}, "have": 11, "partial": 0, "gap": 2, "n_tools": 13}
    f.update(over)
    return f


def test_xray_addepar_math():
    x = xray({"id": "a", "title": "t", "company": "Addepar", "fit_score": 85.5, "fit": _fit()})
    pts = {c["key"]: c["points"] for c in x["components"]}
    assert pts == {"skills": 32.64, "semantic": 16.86, "title": 20.0, "pay": 10.0}
    assert [c["label"] for c in x["components"]] == ["Tool match", "Resume similarity", "Track", "Other factors"]
    assert x["total"] == 85.5 and x["reconciles"] and x["watchlist"]["boost"] == 6.0 and x["penalties"] == []
    assert "compensation" not in str(x).lower()
    assert x["formula"].endswith("= 85.5")


def test_xray_no_watchlist_no_penalties_invented():
    x = xray({"id": "b", "title": "t", "company": "BILL", "fit_score": 78.9,
              "fit": _fit(watchlist=None, components={"skills": 0.8, "semantic": 0.5, "title": 1.0, "pay": 1.0})})
    assert x["watchlist"] is None and x["penalties"] == []
    assert x["total"] == round(100 * (0.4 * 0.8 + 0.3 * 0.5 + 0.2 + 0.1), 1)


def test_xray_real_penalty_shown_and_clamped():
    x = xray({"id": "c", "title": "t", "company": "X", "fit_score": 40.0,
              "fit": _fit(watchlist=None, penalties=[{"why": "clearance required", "points": 25}],
                          components={"skills": 0.5, "semantic": 0.2, "title": 0.7, "pay": 0.5})})
    assert x["penalties"] == [{"why": "clearance required", "points": -25.0}]
    assert x["total"] == round(100 * (0.2 + 0.06 + 0.14 + 0.05) - 25, 1)


def test_xray_missing_components():
    assert xray({"id": "d", "fit": None})["available"] is False


def test_bedrock_sentence_not_split_by_email_dot():
    t = "Reach me at alex@example.com. I run Bedrock in production."
    r = status(t, "bedrock_prod")
    assert r["status"] == "flag" and t[r["matches"][0]["start"]:r["matches"][0]["end"]] == "Bedrock in production"

"""Dec 4 audit fixes: wider target titles, remote-not-stated kept, clearance in title, direct > staffing, stale flag."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from jobassist import filters as F, score as S

CFG = SimpleNamespace(tracks=("A", "B"), remote_only=True, pay_unknown="keep", min_annual=100000, min_hourly=50,
                      watchlist=(), rank_weights=None, ideal_hourly=90)  # example test values, not a real person's
TXT = "We build LLM agents in Python with RAG and OpenAI. " * 20


def job(**kw):
    j = {"title": "Senior AI Engineer", "description": TXT, "remote_scope": "us", "employment": "full_time",
         "pay_max": 200000, "pay_unit": "year", "pay_annual": 200000, "company": "Acme Analytics"}
    j.update(kw)
    j["track"] = F.classify_track(j["title"], j["description"])
    return j


def test_target_titles_are_tracked():
    for t in ["Solutions Engineer", "Senior Software Engineer (Python)", "AI Architect", "Sales Engineer, AI", "Staff Software Engineer"]:
        assert F.classify_track(t, TXT) in ("A", "A+B"), t
    for t in ["Fund Operations Analyst", "Investment Operations Associate", "Fund Accounting Manager"]:
        assert "B" in F.classify_track(t, "x"), t


def test_remote_not_stated_is_kept_and_marked():
    ok, flags = F.apply(job(remote_scope="unknown"), CFG)
    assert ok
    assert any(f["code"] == "remote" and f["ok"] is None and "check location" in f["msg"] for f in flags)
    assert not F.apply(job(remote_scope="onsite"), CFG)[0]


def test_clearance_in_title_fails():
    ok, flags = F.apply(job(title="Forward Deployed Engineer (TS/SCI)"), CFG)
    assert not ok and any(f["code"] == "clearance" for f in flags)


def test_part_time_allowed():
    assert F.apply(job(employment="part_time"), CFG)[0]


def test_staffing_and_stale_rank_lower():
    direct, _, _ = S.rank_adjustments(job(posted_at=datetime.now(timezone.utc)), CFG, False)
    agency, staff, _ = S.rank_adjustments(job(company="Evolutyz Corp", posted_at=datetime.now(timezone.utc)), CFG, None)
    assert staff is True and sum(a["points"] for a in agency) > sum(a["points"] for a in direct)
    old, _, age = S.rank_adjustments(job(posted_at=datetime.now(timezone.utc) - timedelta(days=75)), CFG, False)
    assert age >= 74 and any(a["code"] == "stale" for a in old)


def test_ideal_rate_bonus():
    adj, _, _ = S.rank_adjustments(job(pay_max=110, pay_unit="hour", employment="part_time"), CFG, False)
    assert sum(a["points"] for a in adj) < 0


def test_no_ideal_rate_bonus_when_unset():
    cfg = SimpleNamespace(**{**vars(CFG), "ideal_hourly": None})
    adj, _, _ = S.rank_adjustments(job(pay_max=110, pay_unit="hour", employment="part_time"), cfg, False)
    assert not any(a["code"] == "ideal_rate" for a in adj)


def test_top_pay_score_scales_with_the_floor():
    hi = S.pay_score(job(pay_max=125000, pay_annual=125000), CFG)          # 1.25 x 100k floor
    mid = S.pay_score(job(pay_max=110000, pay_annual=110000), CFG)         # meets floor only
    assert hi == 1.0 and mid == 0.8

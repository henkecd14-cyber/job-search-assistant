from jobassist.contact_events import _name_token, _label_matches
from jobassist.ui_prefs import merge_ui_prefs, _normalize_workspace


def test_domain_label_matches_company_name():
    assert _label_matches("acmesoft", _name_token("Acme Software Solutions"))
    assert _label_matches("acme", _name_token("Acme Robotics"))


def test_domain_label_rejects_lookalikes():
    assert not _label_matches("northstaritinc", _name_token("Northstar Airlines"))
    assert not _label_matches("acmex", _name_token("Acme Robotics"))


def test_queue_nav_becomes_not_reviewed_filter():
    out = _normalize_workspace(merge_ui_prefs({"nav": "queue", "tab": "xray"}))
    assert out["nav"] == "jobs"
    assert out["filters"]["inbox"] == "unreviewed"
    assert out["tab"] == "fit"

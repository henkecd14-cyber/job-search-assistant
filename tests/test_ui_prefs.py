from jobassist.ui_prefs import merge_ui_prefs, DEFAULT_UI_PREFS

def test_defaults_when_empty():
    p = merge_ui_prefs({})
    assert p["view"] == "table"
    assert p["hidden"] == ["status", "match", "track"]
    assert p["sort"] == {"key": "fit", "dir": "desc"}
    assert p["widths"]["fit"] == 64
    assert p["widths"]["email"] == 44

def test_saved_widths_kept_and_new_keys_filled():
    p = merge_ui_prefs({"widths": {"title": 400, "company": 180}})
    assert p["widths"]["title"] == 400
    assert p["widths"]["company"] == 180
    assert p["widths"]["email"] == 44
    assert p["widths"]["apply"] == 44
    assert p["widths"]["fit"] == 64

def test_hidden_not_reset_to_defaults_when_saved():
    p = merge_ui_prefs({"hidden": ["match"]})
    assert p["hidden"] == ["match"]
    # required columns cannot be hidden
    p2 = merge_ui_prefs({"hidden": ["fit", "company", "location"]})
    assert "fit" not in p2["hidden"] and "company" not in p2["hidden"]
    assert p2["hidden"] == ["location"]

def test_unknown_keys_are_kept():
    p = merge_ui_prefs({"future_flag": True, "widths": {"title": 200}})
    assert p["future_flag"] is True
    assert p["widths"]["title"] == 200

def test_later_layer_wins_without_dropping_sibling_keys():
    p = merge_ui_prefs({"filters": {"q": "aws", "track": "A"}, "view": "cards"}, {"filters": {"q": "rag"}})
    assert p["filters"]["q"] == "rag"
    assert p["filters"]["track"] == "A"
    assert p["view"] == "cards"

def test_defaults_object_not_mutated():
    hidden = list(DEFAULT_UI_PREFS["hidden"])
    merge_ui_prefs({"hidden": ["pay"]})
    assert DEFAULT_UI_PREFS["hidden"] == hidden


def test_title_and_contacted_width_floors():
    p = merge_ui_prefs({"widths": {"title": 80, "contacted": 50}})
    assert p["widths"]["title"] == 120
    assert p["widths"]["contacted"] == 118

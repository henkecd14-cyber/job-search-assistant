from jobassist.contacts import parse_from_header, posting_url

def test_parse_keeps_recruiter_dice_alias():
    c = parse_from_header("Jordan Lee <abc-def-ghi@user.dice.com>")
    assert c == {"email": "abc-def-ghi@user.dice.com", "name": "Jordan Lee"}

def test_parse_drops_dice_alert_sender():
    assert parse_from_header("Dice <dice@connect.dice.com>") is None
    assert parse_from_header("Dice Alerts <noreply@connect.dice.com>") is None

def test_parse_drops_noreply():
    assert parse_from_header("Jobs <no-reply@example.com>") is None

def test_posting_url_https_ok():
    assert posting_url("https://dice.com/job-detail/abc") == "https://dice.com/job-detail/abc"

def test_posting_url_rejects_gmail_scheme_and_threads():
    assert posting_url("gmail:00000000000000a2") is None
    assert posting_url("https://mail.google.com/mail/u/0/#all/abc") is None
    assert posting_url("") is None
    assert posting_url(None) is None

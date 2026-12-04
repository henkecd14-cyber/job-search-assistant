"""Single-user dashboard auth. Does not print or assert the live password value."""
from jobassist import auth


def test_password_file_is_configured():
    assert auth.PASSWORD_FILE.name == "dashboard_password"
    assert ".secrets" in str(auth.PASSWORD_FILE)


def test_token_roundtrip(tmp_path, monkeypatch):
    pw = tmp_path / "dashboard_password"
    pw.write_text("test-password-not-used-in-prod\n")
    monkeypatch.setattr(auth, "PASSWORD_FILE", pw)
    assert auth.check_password("test-password-not-used-in-prod")
    assert not auth.check_password("wrong")
    token = auth.issue_token()
    assert auth.verify_token(token)
    assert not auth.verify_token("not-a-token")
    assert not auth.verify_token("")


def test_token_never_bounces_when_signature_contains_dot(tmp_path, monkeypatch):
    """Regression: the HMAC is random bytes and often contains b'.'; every fresh token must verify."""
    pw = tmp_path / "dashboard_password"
    pw.write_text("test-password-not-used-in-prod\n")
    monkeypatch.setattr(auth, "PASSWORD_FILE", pw)
    import time as _t
    base = int(_t.time())
    with_dot = 0
    for i in range(3000):
        monkeypatch.setattr(auth.time, "time", lambda i=i: base + i)
        tok = auth.issue_token()
        import base64 as _b
        raw = _b.urlsafe_b64decode(tok)
        with_dot += b"." in raw[-32:]
        assert auth.verify_token(tok), i
    assert with_dot > 0  # the case that used to fail was exercised


def test_tampered_token_rejected(tmp_path, monkeypatch):
    pw = tmp_path / "dashboard_password"
    pw.write_text("test-password-not-used-in-prod\n")
    monkeypatch.setattr(auth, "PASSWORD_FILE", pw)
    import base64 as _b
    raw = bytearray(_b.urlsafe_b64decode(auth.issue_token()))
    raw[-1] ^= 1
    assert not auth.verify_token(_b.urlsafe_b64encode(bytes(raw)).decode())


def test_login_rate_limit(monkeypatch):
    monkeypatch.setattr(auth, "_failures", [])
    for _ in range(auth.RATE_MAX_FAILS - 1):
        auth.record_failure()
    assert not auth.too_many_failures()
    auth.record_failure()
    assert auth.too_many_failures()
    assert auth.retry_after_s() > 0

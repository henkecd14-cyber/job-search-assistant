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

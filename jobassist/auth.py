"""Single-user password auth for the dashboard (web and API). Never logs the password."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
PASSWORD_FILE = Path(os.environ.get("JOB_DASHBOARD_PASSWORD_FILE") or ROOT / ".secrets" / "dashboard_password")
COOKIE = "jobassist_auth"
TTL_S = 30 * 24 * 3600
SIG_LEN = 32
PUBLIC_PATHS = {"/api/login", "/api/logout", "/api/auth/session"}

# In-memory backoff only (no lockout file). Does not store the password.
_failures: list[float] = []


def password_configured() -> bool:
    return PASSWORD_FILE.is_file() and bool(_load_password())


def _load_password() -> str:
    try:
        return PASSWORD_FILE.read_text().strip()
    except OSError:
        return ""


def _key() -> bytes:
    pwd = _load_password()
    return hashlib.sha256(b"jobassist-dashboard-v1:" + pwd.encode("utf-8")).digest()


def issue_token(ttl: int = TTL_S) -> str:
    exp = int(time.time()) + ttl
    msg = f"v1:{exp}".encode("utf-8")
    sig = hmac.new(_key(), msg, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(msg + b"." + sig).decode("ascii")


def verify_token(token: str | None) -> bool:
    if not token or not _load_password():
        return False
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii"))
        # The signature is 32 random bytes and may itself contain b"." -- split by fixed length,
        # never on the last ".", or ~1 in 9 valid tokens are rejected.
        if len(raw) < SIG_LEN + 2 or raw[-SIG_LEN - 1:-SIG_LEN] != b".":
            return False
        msg, sig = raw[:-SIG_LEN - 1], raw[-SIG_LEN:]
        expected = hmac.new(_key(), msg, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, expected):
            return False
        kind, exp_s = msg.decode("utf-8").split(":")
        if kind != "v1":
            return False
        return int(exp_s) >= int(time.time())
    except Exception:
        return False


def check_password(candidate: str) -> bool:
    pwd = _load_password()
    if not pwd or candidate is None:
        return False
    return hmac.compare_digest(pwd.encode("utf-8"), str(candidate).strip().encode("utf-8"))


RATE_WINDOW_S = 300
RATE_MAX_FAILS = 8


def too_many_failures() -> bool:
    """True after RATE_MAX_FAILS wrong passwords within RATE_WINDOW_S (global, single user)."""
    now = time.time()
    recent = [t for t in _failures if now - t < RATE_WINDOW_S]
    _failures[:] = recent
    return len(recent) >= RATE_MAX_FAILS


def retry_after_s() -> int:
    if not _failures:
        return 0
    return max(1, int(RATE_WINDOW_S - (time.time() - min(_failures))))


_too_many_failures = too_many_failures


def record_failure() -> None:
    _failures.append(time.time())


def cookie_secure(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").split(",")[0].strip()
    return proto.lower() == "https"


def set_session_cookie(response, request: Request, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="lax",
        secure=cookie_secure(request),
        max_age=TTL_S,
        path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(COOKIE, path="/")


def _basic_password(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    if not header.lower().startswith("basic "):
        return None
    try:
        decoded = base64.b64decode(header.split(" ", 1)[1].encode("ascii")).decode("utf-8")
    except Exception:
        return None
    if ":" not in decoded:
        return None
    # Single user: ignore the username, require the password.
    return decoded.split(":", 1)[1]


def request_authorized(request: Request) -> bool:
    token = request.cookies.get(COOKIE)
    if verify_token(token):
        return True
    basic = _basic_password(request)
    if basic is not None and not too_many_failures():
        if check_password(basic):
            return True
        record_failure()
    return False


def unauthorized_response() -> JSONResponse:
    return JSONResponse(
        {"detail": "Unauthorized"},
        status_code=401,
        headers={"WWW-Authenticate": 'Basic realm="Job Assistant"', "Cache-Control": "no-store"},
    )


SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "X-Robots-Tag": "noindex, nofollow",
}


def _secure(resp):
    for k, v in SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    return resp


async def auth_middleware(request: Request, call_next):
    return _secure(await _auth(request, call_next))


async def _auth(request: Request, call_next):
    path = request.url.path
    if path in PUBLIC_PATHS:
        return await call_next(request)
    if not password_configured():
        return JSONResponse(
            {"detail": "Dashboard password is not configured."},
            status_code=503,
            headers={"Cache-Control": "no-store"},
        )
    if request_authorized(request):
        return await call_next(request)
    return unauthorized_response()

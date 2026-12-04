"""Check a dashboard URL: root redirects to /login, login works N times in a row, session reaches the API.
Reads the password from .secrets/dashboard_password; never prints it.
Usage: .venv/bin/python scripts/ops/login_check.py https://host [N]
"""
import http.cookiejar, json, sys, urllib.request, urllib.error
from pathlib import Path

base = sys.argv[1].rstrip("/")
n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
pw = (Path(__file__).resolve().parents[2] / ".secrets" / "dashboard_password").read_text().strip()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None

def status(opener, url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()

plain = urllib.request.build_opener(NoRedirect)
s, h, _ = status(plain, base + "/")
loc = h.get("Location") or h.get("location") or ""
root_ok = s in (302, 303, 307, 308) and (loc.startswith(base + "/login") or loc.startswith("/login")) and "localhost" not in loc and "127.0.0.1" not in loc
print(f"root: {s} -> {loc.replace(base, '') or '(none)'}  {'OK' if root_ok else 'FAIL'}")
s, _, _ = status(plain, base + "/api/jobs")
print(f"api without login: {s}  {'OK' if s == 401 else 'FAIL'}")
s, h, _ = status(plain, base + "/login")
print(f"login page: {s}  frame={h.get('X-Frame-Options') or h.get('x-frame-options')}  {'OK' if s == 200 else 'FAIL'}")

ok = 0
for i in range(n):
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), NoRedirect)
    s1, _, _ = status(op, base + "/api/login", json.dumps({"password": pw}).encode(), {"content-type": "application/json"})
    s2, _, _ = status(op, base + "/")
    s3, _, body = status(op, base + "/api/health")
    good = s1 == 200 and s2 == 200 and s3 == 200
    ok += good
    if not good:
        print(f"  attempt {i+1}: login {s1} root {s2} health {s3}")
print(f"logins: {ok}/{n} OK")
sys.exit(0 if (ok == n and root_ok) else 1)

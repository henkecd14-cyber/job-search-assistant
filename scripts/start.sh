#!/usr/bin/env bash
# Start the job search assistant locally: Postgres, API (127.0.0.1:8010), UI (127.0.0.1:3010).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if command -v pg_isready >/dev/null 2>&1; then
  if ! pg_isready -q -h localhost -p 5432; then
    if command -v pg_ctlcluster >/dev/null 2>&1; then
      sudo pg_ctlcluster 17 main start
    else
      echo "Postgres is not running on localhost:5432. Start it, then re-run." >&2
      exit 1
    fi
  fi
fi
mkdir -p state .secrets
chmod 700 .secrets
PASSFILE=.secrets/dashboard_password
if [ ! -s "$PASSFILE" ]; then
  python3 -c 'import secrets,pathlib; p=pathlib.Path(".secrets/dashboard_password"); p.write_text(secrets.token_urlsafe(24)+"\n"); p.chmod(0o600)'
  echo "Created $PASSFILE (chmod 600). The password is not printed here."
fi
chmod 600 "$PASSFILE"

auth_ok() {
  local url="$1"
  python3 - "$url" "$PASSFILE" << 'PY'
import sys, pathlib
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import base64
url, pwfile = sys.argv[1], sys.argv[2]
pw = pathlib.Path(pwfile).read_text().strip()
token = base64.b64encode(f"user:{pw}".encode()).decode()
req = Request(url, headers={"Authorization": f"Basic {token}"})
try:
    with urlopen(req, timeout=3) as r:
        sys.exit(0 if 200 <= r.status < 300 else 1)
except Exception:
    sys.exit(1)
PY
}

if ! auth_ok "http://127.0.0.1:8010/api/health"; then
  nohup .venv/bin/uvicorn jobassist.server:app --host 127.0.0.1 --port 8010 > state/api.log 2>&1 &
fi
cd web
[ -d node_modules ] || npm install --no-audit --no-fund
[ -f .next/BUILD_ID ] || npx next build
if ! auth_ok "http://127.0.0.1:3010/api/health"; then
  nohup npx next start -H 127.0.0.1 -p 3010 > ../state/web.log 2>&1 &
fi
sleep 3
echo "UI  http://127.0.0.1:3010   API http://127.0.0.1:8010/api/health"
echo "Sign in with the password in .secrets/dashboard_password (file is local-only)."

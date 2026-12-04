#!/usr/bin/env bash
# Keeps the dashboard up: API (127.0.0.1:8010), web (127.0.0.1:3010), and the API tunnel that the
# permanent Vercel site (https://chr-job-dashboard.vercel.app) calls. If the tunnel URL changes, it updates
# the Vercel JOB_API_URL env var and redeploys production. Also runs the daily live Fetch once per day after
# 7:00 AM ET. Never prints the password or tokens. Never applies, emails, or messages anyone.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
export TZ=America/New_York
LOG=state/watchdog.log
SCOPE=christinas-projects-c5724a23
VERCEL_BIN="${VERCEL_BIN:-$(command -v vercel || echo /home/box/.local/bin/vercel)}"
CF="${CF:-/home/box/bin/cloudflared}"
FETCH_HOUR="${FETCH_HOUR:-7}"
mkdir -p state
echo $$ > state/watchdog.pid
log() { echo "$(date '+%Y-%m-%d %I:%M:%S %p %Z') $*" >> "$LOG"; }

api_ok() { .venv/bin/python - << 'PY'
import base64, pathlib, sys, urllib.request
pw = pathlib.Path(".secrets/dashboard_password").read_text().strip()
h = {"Authorization": "Basic " + base64.b64encode(f"u:{pw}".encode()).decode()}
try:
    with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8010/api/auth/session", headers=h), timeout=8) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}
web_ok() { [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 8 http://127.0.0.1:3010/login)" = "200" ]; }
tunnel_ok() {
  local u; u="$(cat state/api_tunnel_url 2>/dev/null)"; [ -n "$u" ] || return 1
  [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$u/api/auth/session")" = "401" ]
}
start_api() { log "restarting API"; pkill -f "uvicorn jobassist.server:app" ; sleep 1
  setsid nohup .venv/bin/uvicorn jobassist.server:app --host 127.0.0.1 --port 8010 >> state/api.log 2>&1 < /dev/null & }
start_web() { log "restarting web"; pkill -f "next start -H 127.0.0.1 -p 3010"; pkill -f "next-server"; sleep 1
  ( cd web && { [ -f .next/BUILD_ID ] || npx next build >> ../state/web.log 2>&1; }
    setsid nohup npx next start -H 127.0.0.1 -p 3010 >> ../state/web.log 2>&1 < /dev/null & ) }
start_tunnel() {
  log "restarting API tunnel"
  [ -f state/api_tunnel.pid ] && kill "$(cat state/api_tunnel.pid)" 2>/dev/null
  : > state/tunnel_api.log
  setsid nohup "$CF" tunnel --protocol http2 --no-autoupdate --no-prechecks --url http://127.0.0.1:8010 >> state/tunnel_api.log 2>&1 < /dev/null &
  echo $! > state/api_tunnel.pid
  local u=""; for _ in $(seq 1 30); do sleep 2; u="$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' state/tunnel_api.log | head -1)"; [ -n "$u" ] && break; done
  [ -n "$u" ] || { log "tunnel did not report a URL"; return 1; }
  for _ in $(seq 1 30); do sleep 3; [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$u/api/auth/session")" = "401" ] && break; done
  local old; old="$(cat state/api_tunnel_url 2>/dev/null)"
  echo "$u" > state/api_tunnel_url
  if [ "$u" != "$old" ]; then
    log "API tunnel URL changed; updating Vercel env and redeploying"
    ( cd web
      "$VERCEL_BIN" env rm JOB_API_URL production --yes --scope "$SCOPE" >> ../state/vercel_watchdog.log 2>&1
      printf '%s' "$u" | "$VERCEL_BIN" env add JOB_API_URL production --scope "$SCOPE" >> ../state/vercel_watchdog.log 2>&1
      "$VERCEL_BIN" deploy --prod --yes --scope "$SCOPE" >> ../state/vercel_watchdog.log 2>&1 ) \
      && log "Vercel redeployed" || log "Vercel redeploy FAILED (see state/vercel_watchdog.log)"
  fi
}
daily_fetch() {
  local today; today="$(date +%F)"
  [ "$(cat state/last_daily_fetch 2>/dev/null)" = "$today" ] && return 0
  [ "$(date +%-H)" -ge "$FETCH_HOUR" ] || return 0
  echo "$today" > state/last_daily_fetch
  log "daily live fetch starting"
  if timeout 3600 .venv/bin/python -m jobassist run --mode live >> state/daily_fetch.log 2>&1; then
    log "daily live fetch finished (run pauses for your review; nothing is applied or sent)"
  else
    log "daily live fetch FAILED (see state/daily_fetch.log)"
  fi
}

log "watchdog started (pid $$)"
fails=0
while true; do
  api_ok || { sleep 3; api_ok || start_api; }
  web_ok || { sleep 3; web_ok || start_web; }
  if tunnel_ok; then fails=0; else fails=$((fails+1)); [ $fails -ge 2 ] && { start_tunnel; fails=0; }; fi
  daily_fetch &   # background; guarded by state/last_daily_fetch so it runs once a day
  sleep 60
done

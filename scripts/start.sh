#!/usr/bin/env bash
# Start the job search assistant locally: Postgres, API (127.0.0.1:8010), UI (127.0.0.1:3010).
set -e
cd /workspace/job-assistant
pg_isready -q -h localhost -p 5432 || sudo pg_ctlcluster 17 main start
mkdir -p state
if ! curl -sf 127.0.0.1:8010/api/health >/dev/null; then
  nohup .venv/bin/uvicorn jobassist.server:app --host 127.0.0.1 --port 8010 > state/api.log 2>&1 &
fi
cd web
[ -d node_modules ] || npm install --no-audit --no-fund
[ -f .next/BUILD_ID ] || npx next build
if ! curl -sf 127.0.0.1:3010 >/dev/null; then
  nohup npx next start -H 127.0.0.1 -p 3010 > ../state/web.log 2>&1 &
fi
sleep 3
echo "UI  http://127.0.0.1:3010   API http://127.0.0.1:8010/api/health"

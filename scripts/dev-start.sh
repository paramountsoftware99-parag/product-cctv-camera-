#!/usr/bin/env bash
# Development: start PostgreSQL (if installed as a service), API, worker and web dev server.
# Logs go to /tmp/{api,worker,vite}.log.
set -e
cd "$(dirname "$0")/.."
command -v service >/dev/null && (sudo service postgresql start >/dev/null 2>&1 || true)
cd backend && . .venv/bin/activate
alembic upgrade head >/tmp/alembic.log 2>&1
nohup uvicorn app.main:app --port 8000 >/tmp/api.log 2>&1 &
nohup python -m app.worker.main >/tmp/worker.log 2>&1 &
cd ../frontend && nohup npx vite --port 5173 >/tmp/vite.log 2>&1 &
sleep 5 && echo "API http://localhost:8000/api/docs · Web http://localhost:5173"

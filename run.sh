#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
[ -f web/dist/index.html ] || (cd web && npm install && npm run build)
.venv/bin/uvicorn server:app --host 127.0.0.1 --port 8000

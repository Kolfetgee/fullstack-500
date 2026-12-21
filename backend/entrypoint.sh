#!/bin/sh
set -eu

python -m app.bootstrap
exec uvicorn app.main:app --host "${BACKEND_HOST:-0.0.0.0}" --port "${BACKEND_PORT:-8000}"

#!/usr/bin/env bash
# Start the AI service on port 8000 (creates the virtual environment on first run).
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d venv ]; then
    python3 -m venv venv
    ./venv/bin/pip install -r requirements.txt
fi
exec ./venv/bin/uvicorn main:app --host 0.0.0.0 --port "${AI_SERVICE_PORT:-8000}"

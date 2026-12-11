#!/usr/bin/env bash
# One command to run the project on localhost:
#   ./start.sh            (or: bash start.sh)
# Creates a Python virtual environment, installs requirements, starts MySQL in
# Docker if nothing is listening yet, and opens the app at http://localhost:8501.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8501}"

# 1. Python 3.10+
PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  echo "Python 3.10 or newer is required (found: $("$PY" --version 2>&1))."
  echo "Install it with: brew install python@3.12"
  exit 1
fi

# 2. Virtual environment and packages (reinstalled only when requirements.txt changes)
[ -d .venv ] || "$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
REQ_HASH="$(shasum requirements.txt | cut -d' ' -f1)"
if [ "$(cat .venv/.req-hash 2>/dev/null || true)" != "$REQ_HASH" ]; then
  echo "Installing Python packages..."
  pip install -q --upgrade pip
  pip install -q -r requirements.txt
  echo "$REQ_HASH" > .venv/.req-hash
fi

# 3. Settings
[ -f .env ] || cp .env.example .env

# 4. MySQL
mysql_up() { python -c "from fw.db import connect; connect(database=False, connect_timeout=2).close()" 2>/dev/null; }
if ! mysql_up; then
  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    echo "Starting MySQL in Docker..."
    docker compose up -d
    printf "Waiting for MySQL"
    for _ in $(seq 1 90); do
      mysql_up && break
      printf "."; sleep 2
    done
    echo
  fi
fi
if ! mysql_up; then
  echo "MySQL is not reachable with the settings in .env."
  echo "  Docker:   open Docker Desktop, then run ./start.sh again"
  echo "  Homebrew: brew services start mysql@8.4, and set MYSQL_PASSWORD= in .env"
  echo "The app will still open; its Setup page shows the connection error."
fi

# 5. App
echo "Opening http://localhost:${PORT}  (Ctrl+C to stop)"
exec streamlit run app.py --server.port "$PORT" --browser.gatherUsageStats false

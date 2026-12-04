#!/usr/bin/env sh
# Starts the Calliope web app and opens it in the browser (UX-1); extra arguments go to
# `python -m tools.serve` (for example `--port 8766`).
set -e
root=$(cd "$(dirname "$0")" && pwd)
cd "$root"
if [ -x "$root/.venv/bin/python" ]; then
  python="$root/.venv/bin/python"
elif [ -n "$VIRTUAL_ENV" ] && [ -x "$VIRTUAL_ENV/bin/python" ]; then
  python="$VIRTUAL_ENV/bin/python"
else
  python=$(command -v python3 || command -v python)
fi
if [ -f "$root/.env" ]; then
  set -- --env-file "$root/.env" "$@"
fi
PYTHONPATH="$root" exec "$python" -m tools.serve --open "$@"

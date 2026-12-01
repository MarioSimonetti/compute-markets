#!/usr/bin/env bash
# Launch the dashboard.  Prefers the project's conda env, falls back to whatever
# python is on PATH.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  for c in "$HOME/miniconda3/envs/drw-compute/bin/python" \
           "$HOME/anaconda3/envs/drw-compute/bin/python" \
           "./.venv/bin/python" "$(command -v python3 || true)"; do
    if [[ -x "$c" ]] && "$c" -c 'import dash, numpy, scipy, plotly' 2>/dev/null; then
      PY="$c"; break
    fi
  done
fi

if [[ -z "$PY" ]]; then
  echo "No interpreter with the dependencies installed was found." >&2
  echo "Create one with:" >&2
  echo "  conda create -y -n drw-compute python=3.12" >&2
  echo "  conda run -n drw-compute pip install -r requirements.txt" >&2
  exit 1
fi

PORT="${PORT:-8060}"
echo "Serving on http://127.0.0.1:${PORT}  (interpreter: $PY)"
exec "$PY" app.py --port "$PORT" "$@"

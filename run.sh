#!/usr/bin/env bash
# Build the front end if it is missing, then serve the API and the bundle.
#
# Everything the browser shows comes from Python over JSON; the bundle is
# static.  Once `web/dist` exists, node is not needed again to run this.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  for c in "$HOME/miniconda3/envs/compute-markets/bin/python" \
           "$HOME/anaconda3/envs/compute-markets/bin/python" \
           "$HOME/miniconda3/envs/drw-compute/bin/python" \
           "$HOME/anaconda3/envs/drw-compute/bin/python" \
           "./.venv/bin/python" "$(command -v python3 || true)"; do
    if [[ -x "$c" ]] && "$c" -c 'import flask, numpy, scipy' 2>/dev/null; then
      PY="$c"; break
    fi
  done
fi

if [[ -z "$PY" ]]; then
  echo "No interpreter with the dependencies installed was found." >&2
  echo "Create one with:" >&2
  echo "  conda create -y -n compute-markets python=3.12" >&2
  echo "  conda run -n compute-markets pip install -r requirements.txt" >&2
  exit 1
fi

if [[ ! -f web/dist/index.html ]]; then
  if ! command -v npm >/dev/null; then
    echo "web/dist is missing and npm is not installed." >&2
    echo "Install node, or run the API alone: $PY app.py" >&2
    exit 1
  fi
  echo "Building the front end (first run only)…"
  (cd web && npm install --silent && npm run build)
fi

PORT="${PORT:-8060}"
echo "Serving on http://127.0.0.1:${PORT}  (interpreter: $PY)"
exec "$PY" app.py --port "$PORT" "$@"

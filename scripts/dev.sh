#!/usr/bin/env bash
# Run the whole stack: local Postgres, migrations, backend API (+ its job worker) and frontend.
#
#   scripts/dev.sh              # local throwaway Postgres in .pgdata/ (port 54329)
#   scripts/dev.sh --remote     # use the database configured in backend/.env (PG* vars)
#   PG_KEEP=1 scripts/dev.sh    # leave the local Postgres running afterwards
#
# Backend: http://127.0.0.1:8000/docs    Frontend: http://localhost:4321
# Ctrl-C stops everything. Output of both servers is prefixed and also tee'd to .run-logs/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$ROOT/.run-logs"
PG="$ROOT/scripts/pg-local.sh"
REMOTE=0
[[ "${1:-}" == "--remote" ]] && REMOTE=1

need() { command -v "$1" >/dev/null || { echo "Missing required tool: $1" >&2; exit 1; }; }
need uv
need pnpm

mkdir -p "$LOGS"

# First-run setup: env files and dependencies.
[[ -f "$ROOT/backend/.env" ]] || cp "$ROOT/backend/.env.example" "$ROOT/backend/.env"
[[ -f "$ROOT/frontend/.env" ]] || cp "$ROOT/frontend/.env.example" "$ROOT/frontend/.env"
(cd "$ROOT/backend" && uv sync --quiet)
[[ -d "$ROOT/frontend/node_modules" ]] || (cd "$ROOT/frontend" && pnpm install)

if [[ $REMOTE -eq 0 ]]; then
  # backend/.env may set PGHOST (remote DB), which would override the URL below.
  unset PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD
  "$PG" start
  export BOOKSHELF_DATABASE_URL="$("$PG" url)"
fi
(cd "$ROOT/backend" && uv run python -m app.db.migrate)

# Send TERM to every descendant of a pid (children first collected, then signalled).
killtree() {
  local child
  for child in $(pgrep -P "$1"); do killtree "$child"; kill -TERM "$child" 2>/dev/null || true; done
}

cleanup() {
  trap - EXIT INT TERM
  echo; echo "Stopping…"
  # Signal the whole process tree: pnpm does not forward TERM to the Astro node process.
  killtree $$
  wait 2>/dev/null || true
  if [[ $REMOTE -eq 0 && -z "${PG_KEEP:-}" ]]; then "$PG" stop || true; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# Run a command in a directory, prefixing every output line with a label.
run() {
  local label="$1" dir="$2"; shift 2
  (cd "$dir" && exec "$@") 2>&1 | tee "$LOGS/$label.log" | sed -u "s/^/[$label] /" &
}

run backend  "$ROOT/backend"  uv run fastapi dev app/main.py
run frontend "$ROOT/frontend" pnpm dev

echo "Backend:  http://127.0.0.1:8000/docs"
echo "Frontend: http://localhost:4321"
wait

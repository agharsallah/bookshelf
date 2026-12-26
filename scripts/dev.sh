#!/usr/bin/env bash
# Run the whole stack: database, migrations, backend API (+ its job worker) and frontend.
#
# When backend/.env sets PGHOST, that hosted database is the only one used: the same library as
# the site (docs/DEPLOY.md). Without it: a local Postgres in .pgdata/ (port 54329, or the next
# free), left running afterwards with PG_KEEP=1.
#
# Backend: http://127.0.0.1:8000/docs    Frontend: http://localhost:4321
# Ctrl-C stops everything. Output of both servers is prefixed and also tee'd to .run-logs/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$ROOT/.run-logs"
PG="$ROOT/scripts/pg-local.sh"
ENV_FILE="$ROOT/backend/.env"
# One value of backend/.env, without its comment or quotes.
from_env() { sed -n "s/^$1=//p" "$ENV_FILE" 2>/dev/null | tail -1 | sed -E 's/[[:space:]]+#.*$//; s/^"(.*)"$/\1/'; }
REMOTE=0
[[ -n "$(from_env PGHOST)" ]] && REMOTE=1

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
  # backend/.env may set PGHOST and a Qdrant URL (the main library's). An empty variable wins
  # over that file; an unset one does not. Without a URL, vectors stay on disk in .qdrant/.
  unset PGPORT PGDATABASE PGUSER PGPASSWORD
  export PGHOST="" BOOKSHELF_QDRANT_URL="" BOOKSHELF_QDRANT_API_KEY=""
  "$PG" start
  BOOKSHELF_DATABASE_URL="$("$PG" url)"
  export BOOKSHELF_DATABASE_URL
  echo "Using a local database: backend/.env sets no PGHOST."
else
  echo "Using the hosted database at $(from_env PGHOST)."
  # The hosted search index listens on its server only: reach it through SSH.
  TUNNEL="$(from_env BOOKSHELF_QDRANT_TUNNEL)"
  if [[ -n "$TUNNEL" ]]; then
    # shellcheck disable=SC2086  # the value is ssh's arguments
    ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L $TUNNEL &
  fi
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

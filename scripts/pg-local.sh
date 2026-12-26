#!/usr/bin/env bash
# Project-local Postgres for development and tests.
#
# Runs an isolated cluster in .pgdata/ on port 54329 with trust auth on localhost only,
# so it never collides with a system Postgres and needs no password. Production data
# lives in Supabase; this cluster is disposable.
#
#   scripts/pg-local.sh start     # init on first run, then start
#   scripts/pg-local.sh stop
#   scripts/pg-local.sh status
#   scripts/pg-local.sh reset     # stop, wipe, re-init, re-migrate
#
# When another program holds the port, the cluster starts on the next free one; `url` always
# prints the port in use. PG_LOCAL_PORT chooses the port to try first.
#
# Override the binaries with PG_BIN=/path/to/bin if autodetection picks the wrong one.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="$ROOT/.pgdata"
WANTED_PORT="${PG_LOCAL_PORT:-54329}"
DB="${PG_LOCAL_DB:-bookshelf}"
USER_NAME="bookshelf"

find_bin() {
  if [[ -n "${PG_BIN:-}" ]]; then echo "$PG_BIN"; return; fi
  for candidate in \
    /opt/homebrew/opt/postgresql@17/bin /opt/homebrew/opt/postgresql@16/bin \
    /Library/PostgreSQL/17/bin /Library/PostgreSQL/16/bin /Library/PostgreSQL/15/bin \
    /usr/lib/postgresql/17/bin /usr/lib/postgresql/16/bin; do
    [[ -x "$candidate/initdb" ]] && { echo "$candidate"; return; }
  done
  command -v initdb >/dev/null && { dirname "$(command -v initdb)"; return; }
  echo "No Postgres server binaries found; set PG_BIN." >&2
  exit 1
}

BIN="$(find_bin)"
running() { "$BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1; }
in_use() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# The running cluster's port (the 4th line of its pid file), else the one to try first.
current_port() {
  if running; then sed -n 4p "$DATA/postmaster.pid"; else echo "$WANTED_PORT"; fi
}

# WANTED_PORT, or the next free one. 54330 is left to scripts/pg-podman.sh.
free_port() {
  local port
  for port in "$WANTED_PORT" $(seq 54331 54349); do
    if ! in_use "$port"; then echo "$port"; return; fi
  done
  echo "No free port for Postgres: $WANTED_PORT and 54331-54349 are taken." >&2
  return 1
}

PORT="$(current_port)"
psql_local() { "$BIN/psql" -h 127.0.0.1 -p "$PORT" -U "$USER_NAME" -v ON_ERROR_STOP=1 -q "$@"; }

init() {
  [[ -d "$DATA" ]] && return
  "$BIN/initdb" -D "$DATA" -U "$USER_NAME" --auth=trust --encoding=UTF8 --locale=C >/dev/null
  {
    echo "listen_addresses = '127.0.0.1'"
    echo "port = $PORT"
    echo "unix_socket_directories = '$DATA'"
    echo "fsync = off"                 # disposable dev/test cluster: speed over durability
    echo "synchronous_commit = off"
    echo "full_page_writes = off"
  } >> "$DATA/postgresql.conf"
}

start() {
  init
  if ! running; then
    PORT="$(free_port)"
    if [[ "$PORT" != "$WANTED_PORT" ]]; then
      echo "Port $WANTED_PORT is taken by another program; using $PORT."
      echo "For the backend tests: export BOOKSHELF_TEST_ADMIN_URL=postgresql://$USER_NAME@127.0.0.1:$PORT/postgres"
    fi
    if ! "$BIN/pg_ctl" -D "$DATA" -l "$DATA/server.log" -o "-p $PORT" -w start >/dev/null; then
      echo "Postgres did not start. The end of $DATA/server.log:" >&2
      tail -n 5 "$DATA/server.log" >&2
      exit 1
    fi
  fi
  if ! psql_local -d postgres -Atc "select 1 from pg_database where datname = '$DB'" | grep -q 1; then
    psql_local -d postgres -c "create database $DB"
    # PGHOST empty, not unset: backend/.env may set it, and it would win over the URL.
    (cd "$ROOT/backend" && PGHOST="" BOOKSHELF_DATABASE_URL="$(url)" uv run python -m app.db.migrate)
  fi
  echo "Postgres ready: $(url)"
}

url() { echo "postgresql+psycopg://$USER_NAME@127.0.0.1:$PORT/$DB"; }

case "${1:-start}" in
  start)  start ;;
  stop)   "$BIN/pg_ctl" -D "$DATA" -w stop >/dev/null && echo "stopped" ;;
  status) "$BIN/pg_ctl" -D "$DATA" status ;;
  url)    url ;;
  reset)  "$BIN/pg_ctl" -D "$DATA" -w stop >/dev/null 2>&1 || true; rm -rf "$DATA"; start ;;
  *) echo "usage: $0 {start|stop|status|url|reset}" >&2; exit 2 ;;
esac

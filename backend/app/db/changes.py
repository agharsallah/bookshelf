"""Has a table changed? A cheap answer for results derived from whole tables (`app.db.derived`).

Two counters make a table's version:

- **Ours**: every statement this process runs is checked for the tables it writes, and
  their counters move when its transaction commits. Your own edit shows on the next read.
- **Postgres's**: the rows inserted, updated and deleted per table (`pg_stat_user_tables`),
  which also counts other processes: a worker, the app on another computer, a cascade. The
  server reports those up to about ten seconds after the commit.

Neither reads the tables, so asking costs the same however large they grow.
"""

import re
import threading
from collections import Counter
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, Engine, event, text
from sqlmodel import Session

Version = tuple[Any, ...]

# Words that follow `update` in other clauses (`for update skip locked`, `do update set`) count
# tables that do not exist, which nothing asks about.
_WRITES = re.compile(
    r'\b(?:insert\s+into|update|delete\s+from|truncate(?:\s+table)?)\s+(?:only\s+)?(?:public\.)?"?(\w+)',
    re.IGNORECASE,
)
_TOUCHED = "tables_written"

_STATS = text(
    "select relname, n_tup_ins, n_tup_upd, n_tup_del from pg_stat_user_tables "
    "where schemaname = 'public' and relname = any(:tables) order by relname"
)

_lock = threading.Lock()
_commits: Counter[str] = Counter()


def _note_writes(conn: Connection, _cursor: Any, statement: str, *_: Any) -> None:
    if tables := _WRITES.findall(statement):
        conn.info.setdefault(_TOUCHED, set()).update(t.lower() for t in tables)


def _committed(conn: Connection) -> None:
    if tables := conn.info.pop(_TOUCHED, None):
        with _lock:
            _commits.update(tables)


def _rolled_back(conn: Connection) -> None:
    conn.info.pop(_TOUCHED, None)


def watch(engine: Engine) -> Engine:
    """Count the tables written through `engine` from now on."""
    event.listen(engine, "before_cursor_execute", _note_writes)
    event.listen(engine, "commit", _committed)
    event.listen(engine, "rollback", _rolled_back)
    return engine


def version(session: Session, tables: Sequence[str]) -> Version:
    """Changes whenever a row of `tables` may have. Read it *before* the tables: a write that
    lands in between then belongs to the next version, never to this one."""
    with _lock:
        ours = tuple(_commits[t] for t in tables)
    database = str(session.get_bind().engine.url)
    theirs = tuple(tuple(r) for r in session.execute(_STATS, {"tables": list(tables)}).all())
    return database, ours, theirs

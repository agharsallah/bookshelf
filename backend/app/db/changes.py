"""Has a table changed? A cheap answer for results worked out from the database and kept
(`app.db.derived`), and which tables such a result reads.

Two counters make a table's version:

- **Ours**: every statement this process runs is checked for the tables it writes, and
  their counters move when its transaction commits. Your own edit shows on the next read.
- **Postgres's**: the rows inserted, updated and deleted per table (`pg_stat_user_tables`),
  which also counts other processes: a worker, the app on another computer, a cascade. A
  commit through a watched engine reports them there and then, so a finished job shows on the
  next read too. Anything else (`psql`, a sync) shows within about ten seconds.

Neither reads the tables, so asking costs the same however large they grow.
"""

import re
import threading
from collections import Counter
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy import Connection, Engine, event, text
from sqlmodel import Session

Versions = dict[str, tuple[int, ...]]

# Words that follow `update` in other clauses (`for update skip locked`, `do update set`) count
# tables that do not exist, which nothing asks about.
_WRITES = re.compile(
    r'\b(?:insert\s+into|update|delete\s+from|truncate(?:\s+table)?)\s+(?:only\s+)?(?:public\.)?"?(\w+)',
    re.IGNORECASE,
)
_WORDS = re.compile(r"\w+")
_TOUCHED = "tables_written"
# A worker's heartbeat, every few seconds: no kept result reads it, so it is not reported.
_QUIET = frozenset({"workers"})

_STATS = text(
    "select relname, n_tup_ins, n_tup_upd, n_tup_del from pg_stat_user_tables "
    "where schemaname = 'public'"
)

_FLUSH_SINCE = (15,)  # Postgres 15; an older server reports in its own time

_lock = threading.Lock()
_commits: Counter[str] = Counter()
# The words of every statement run while a result is being worked out, in this context.
_reading: ContextVar[set[str] | None] = ContextVar("reading", default=None)


def _note_statement(conn: Connection, _cursor: Any, statement: str, *_: Any) -> None:
    if tables := _WRITES.findall(statement):
        conn.info.setdefault(_TOUCHED, set()).update(t.lower() for t in tables)
    if (words := _reading.get()) is not None:
        words.update(_WORDS.findall(statement.lower()))


def _committing(conn: Connection) -> None:
    """Just before the commit: have Postgres report this transaction's rows with it."""
    tables = conn.info.pop(_TOUCHED, None)
    if not tables:
        return
    if not tables <= _QUIET and (conn.dialect.server_version_info or (0,)) >= _FLUSH_SINCE:
        conn.exec_driver_sql("select pg_stat_force_next_flush()")
    with _lock:
        _commits.update(tables)


def _rolled_back(conn: Connection) -> None:
    conn.info.pop(_TOUCHED, None)


def watch(engine: Engine) -> Engine:
    """Count the tables written through `engine` from now on."""
    event.listen(engine, "before_cursor_execute", _note_statement)
    event.listen(engine, "commit", _committing)
    event.listen(engine, "rollback", _rolled_back)
    return engine


def versions(session: Session) -> Versions:
    """Every table's version now. Read it *before* the tables: a write that lands in between
    then belongs to the next version, never to this one."""
    with _lock:
        ours = dict(_commits)
    rows = session.execute(_STATS).all()
    return {name: (ours.get(name, 0), *counts) for name, *counts in rows}


@contextmanager
def recording() -> Iterator[set[str]]:
    """Collects the words of the statements run inside: the tables read are among them
    (`tables_in`). A recording inside another adds to it as well."""
    words: set[str] = set()
    outer = _reading.get()
    token = _reading.set(words)
    try:
        yield words
    finally:
        _reading.reset(token)
        if outer is not None:
            outer |= words


def also_read(tables: Collection[str]) -> None:
    """A kept result was used in place of its queries: whoever is recording read its tables."""
    if (words := _reading.get()) is not None:
        words.update(tables)

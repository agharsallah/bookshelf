"""Results worked out from the database, kept in memory until a table they read changes.

The tables are not declared: they are noted while the result is worked out (every table
whose name appears in a statement it runs), so a query added later is covered too. Keep only
what depends on nothing but the database and the key; the time, a file or a setting would
need to be in the key. Load everything inside `compute`: a row read before it is not noted.

Kept values are shared between requests: treat them as read-only.
"""

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from typing import Any, cast

from sqlmodel import Session

from app.db.changes import Versions, also_read, recording, versions

CAPACITY = 256


@dataclass(slots=True)
class _Entry:
    lock: threading.Lock = field(default_factory=threading.Lock)
    # The version of each table it read, from just before it was worked out. None: not yet.
    read: Versions | None = None
    value: Any = None


_lock = threading.Lock()
_entries: OrderedDict[Hashable, _Entry] = OrderedDict()


def _entry(key: Hashable) -> _Entry:
    with _lock:
        entry = _entries.setdefault(key, _Entry())
        _entries.move_to_end(key)
        while len(_entries) > CAPACITY:
            _entries.popitem(last=False)
        return entry


def derived[T](session: Session, key: Hashable, compute: Callable[[], T]) -> T:
    """`compute()`, or what it returned last time if no table it read changed since.
    Requests for the same key wait for one computation instead of each starting their own."""
    now = versions(session)
    entry = _entry((str(session.get_bind().engine.url), key))
    with entry.lock:
        if entry.read is None or any(now.get(t) != seen for t, seen in entry.read.items()):
            entry.read = None  # should `compute` fail, the next request tries again
            with recording() as words:
                entry.value = compute()
            entry.read = {t: seen for t, seen in now.items() if t in words}
        also_read(entry.read)
        return cast(T, entry.value)

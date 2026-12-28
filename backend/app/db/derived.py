"""Results computed from whole tables, kept in memory until one of those tables changes.

For reads that are costly and change rarely: the atlas, the shape of every book. Name every
table the result reads; `documents` belongs in each list, since deleting one cascades. A
result that also depends on the time or on settings needs them in its key.

Kept values are shared between requests: treat them as read-only.
"""

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

from sqlmodel import Session

from app.db.changes import Version, version

CAPACITY = 32


@dataclass(slots=True)
class _Entry:
    lock: threading.Lock = field(default_factory=threading.Lock)
    version: Version | None = None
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


def derived[T](
    session: Session, key: Hashable, tables: Sequence[str], compute: Callable[[], T]
) -> T:
    """`compute()`, or what it returned last time if no row of `tables` changed since.
    Requests for the same key wait for one computation instead of each starting their own."""
    now = version(session, tables)
    entry = _entry(key)
    with entry.lock:
        if entry.version != now:
            entry.value = compute()
            entry.version = now
        return cast(T, entry.value)

"""The one row that holds every choice made in the settings, each under its own key.

A choice never made is absent, so its reader supplies the default. Every reader also checks what
it finds: a stored value that no longer validates falls back to the default instead of failing.
"""

from typing import Any

from sqlmodel import Session

from app.models import AppSettings
from app.models._columns import utcnow
from app.models.app_settings import SINGLETON_ID


def read(session: Session, key: str) -> Any:
    """What was chosen for `key`, as stored; None when it never was."""
    row = session.get(AppSettings, SINGLETON_ID)
    return (row.data if row else {}).get(key)


def save(session: Session, key: str, value: Any) -> None:
    """Replace one choice, leaving the others as stored. Commits."""
    row = session.get(AppSettings, SINGLETON_ID) or AppSettings()
    row.data = {**row.data, key: value}
    row.updated_at = utcnow()
    session.add(row)
    session.commit()

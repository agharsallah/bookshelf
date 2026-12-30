"""`index_layout`: which layout the search index was last rebuilt for (retrieval's `layout`)."""

from sqlmodel import Session

from app.settings.application.store import read, save


def index_layout(session: Session) -> int | None:
    """The layout number the search index was last rebuilt for (retrieval's `layout`)."""
    stored = read(session, "index_layout")
    return stored if isinstance(stored, int) else None


def set_index_layout(session: Session, layout: int) -> None:
    save(session, "index_layout", layout)

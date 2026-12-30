"""`pills`: whether a feed running low queues `make-pills` on its own, and how many chapters it
may queue a day (docs/PILLS.md §5).
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from typing import Any

from sqlmodel import Session

from app.settings.application.store import read, save

MAX_CHAPTERS_PER_DAY = 50  # the highest daily cap the settings accept


@dataclass(frozen=True, slots=True)
class PillsSettings:
    """`auto_generate`: a feed running low queues make-pills for chapters with no composed
    pills (`app.pills.application.generate.top_up`). `max_chapters_per_day`: at most that many
    make-pills
    jobs a day from those top-ups (explicit `POST /pills/generate` requests are not capped)."""

    auto_generate: bool = True
    max_chapters_per_day: int = 4


def pills_settings(session: Session) -> PillsSettings:
    """The stored pill settings; a value that no longer validates falls back to its default."""
    stored = read(session, "pills")
    default = PillsSettings()
    if not isinstance(stored, dict):
        return default
    auto, cap = stored.get("auto_generate"), stored.get("max_chapters_per_day")
    if not (isinstance(cap, int) and not isinstance(cap, bool) and 0 < cap <= MAX_CHAPTERS_PER_DAY):
        cap = default.max_chapters_per_day
    return PillsSettings(
        auto_generate=auto if isinstance(auto, bool) else default.auto_generate,
        max_chapters_per_day=cap,
    )


def set_pills_settings(session: Session, changes: Mapping[str, Any]) -> PillsSettings:
    """Merge `changes` (validated by the wire schema) into the stored pill settings."""
    known = {k: v for k, v in changes.items() if k in {"auto_generate", "max_chapters_per_day"}}
    merged = replace(pills_settings(session), **known)
    save(session, "pills", asdict(merged))
    return merged

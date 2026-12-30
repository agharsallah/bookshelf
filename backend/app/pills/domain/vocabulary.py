"""The kinds of pills, and what you can do with one (docs/PILLS.md).

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


class PillKind(StrEnum):
    """`pills.kind` (docs/PILLS.md §2); `review` is synthesized at feed time, never stored."""

    INSIGHT = "insight"
    REMEMBER = "remember"
    ANTIPATTERN = "antipattern"
    QUOTE = "quote"
    DEFINITION = "definition"
    NUMBER = "number"
    FIGURE = "figure"
    DIAGRAM = "diagram"
    QUIZ = "quiz"
    FLIP = "flip"
    CLAIM = "claim"
    MATH = "math"
    CONNECTION = "connection"
    LISTEN = "listen"
    HOOK = "hook"
    REVIEW = "review"

    @property
    def is_stored(self) -> bool:
        return self is not PillKind.REVIEW


class PillEventKind(StrEnum):
    """`pill_events.kind`: what you did with a pill."""

    SEEN = "seen"
    DWELL = "dwell"
    ANSWER = "answer"
    SAVE = "save"
    UNSAVE = "unsave"
    SKIP = "skip"
    TOO_EASY = "too_easy"
    CONFUSING = "confusing"
    OPEN_SOURCE = "open_source"

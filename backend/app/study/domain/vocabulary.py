"""The words of studying: notes, recalls, reviews and where attention went.

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


class NoteColor(StrEnum):
    AMBER = "amber"
    ROSE = "rose"
    SAGE = "sage"
    SKY = "sky"
    VIOLET = "violet"


class NoteTarget(StrEnum):
    """What a note marks: the source text, or a passage of a chapter's reading pane."""

    SOURCE = "source"
    CHAPTER_DISTILLATION = "chapter_distillation"
    CHAPTER_SUMMARY = "chapter_summary"


class RecallKind(StrEnum):
    """What a recall holds: the chapter from memory, or what you expected it to argue."""

    RECALL = "recall"
    PREDICTION = "prediction"


class ReviewSource(StrEnum):
    """Where a review item came from (its `source_key` is unique within the source)."""

    RECALL = "recall"  # an idea a recall missed or half-recalled
    QUESTION = "question"  # the "why is this true?" a graded recall asked
    FLASHCARD = "flashcard"  # a flashcard you marked
    PILL = "pill"  # a pill you saved or missed (docs/PILLS.md §6)


class Surface(StrEnum):
    """Where attention went (`activity_minutes.surface`)."""

    READ = "read"  # the source text in the reader
    LISTEN = "listen"  # a recording playing: a chapter read aloud or an episode
    STUDY = "study"  # quiz, flashcards, FAQ, glossary, quotes
    RECALL = "recall"  # writing a chapter from memory, or a prediction
    REVIEW = "review"  # spaced reviews
    DISTILL = "distill"  # the brief, the guide: what the pipeline wrote
    EXPLORE = "explore"  # search, the concept graph, the map
    PILLS = "pills"  # the pills feed (docs/PILLS.md)

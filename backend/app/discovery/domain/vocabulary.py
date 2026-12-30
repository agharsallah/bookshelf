"""The words of Discover: runs, tracks, feedback, questions and reports (docs/DISCOVERY.md).

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


class DiscoverySource(StrEnum):
    ARXIV = "arxiv"
    HUGGINGFACE = "huggingface"
    OPENALEX = "openalex"


class DiscoveryTrack(StrEnum):
    NEW = "new"  # just published
    PROVEN = "proven"  # well cited for its age


class DiscoveryStage(StrEnum):
    """`discovery_runs.stage`: the stage to run next, or `done`."""

    COLLECT = "collect"
    RANK = "rank"
    WRITE = "write"
    DONE = "done"


class DiscoveryTrigger(StrEnum):
    SCHEDULE = "schedule"
    MANUAL = "manual"


class DiscoveryFeedbackKind(StrEnum):
    SAVE = "save"
    DISMISS = "dismiss"
    MORE_LIKE_THIS = "more_like_this"


class QuestionKind(StrEnum):
    """Whether a digest's question is about something you met, or asked before you read it."""

    RECALL = "recall"
    GUESS = "guess"


class AnswerVerdict(StrEnum):
    KNEW = "knew"
    PARTLY = "partly"
    MISSED = "missed"


class ReportProblem(StrEnum):
    """What is wrong with something the model wrote (docs/QUALITY.md)."""

    WRONG = "wrong"
    UNCLEAR = "unclear"
    MISSING = "missing"  # it leaves out what matters


class ExplanationKind(StrEnum):
    """What you can ask Discover to make of a paper (docs/DISCOVERY.md §11)."""

    SIMPLE = "simple"  # explain-paper: from zero, in steps
    VISUAL = "visual"  # draw-paper: a diagram of how it works, a chart of its result
    QUESTION = "question"  # ask-paper: your own question, answered from the text

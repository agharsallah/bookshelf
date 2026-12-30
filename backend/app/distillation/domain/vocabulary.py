"""What the skills write, who wrote it, and where its review stands.

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


class ArtifactType(StrEnum):
    OUTLINE_OVERRIDE = "outline_override"
    FIGURE_DESCRIPTION = "figure_description"
    CODE_EXPLANATION = "code_explanation"
    MATH_DESCRIPTION = "math_description"
    TABLE_EXPLANATION = "table_explanation"
    CHAPTER_SUMMARY = "chapter_summary"
    BOOK_SUMMARY = "book_summary"
    SECTION_NOTE = "section_note"
    CHAPTER_DISTILLATION = "chapter_distillation"
    BOOK_BRIEF = "book_brief"
    BOOK_GUIDE = "book_guide"
    STRUCTURED_NOTE = "structured_note"
    CONCEPT_LINKS = "concept_links"
    QUOTE_SET = "quote_set"
    FAQ = "faq"
    QUIZ = "quiz"
    FLASHCARDS = "flashcards"
    GLOSSARY = "glossary"
    AUDIO_SUMMARY = "audio_summary"
    SALIENCE_MARKS = "salience_marks"
    # Papers (docs/PAPERS.md §4)
    PAPER_CARD = "paper_card"  # dissect-paper: the paper's brief
    PAPER_EXPLAINER = "paper_explainer"  # simplify-paper, variant = level
    CLAIM_SET = "claim_set"  # extract-claims → materialized into `claims`
    RESULTS_TABLE = "results_table"  # extract-results
    CITATION_INTENTS = "citation_intents"  # classify-citations → paper_references.intent
    PAPER_ASSESSMENT = "paper_assessment"  # assess-paper (the model's verdict, P8)
    PAPER_REVIEW = "paper_review"  # review-paper: peer-review report
    NOTATION_TABLE = "notation_table"  # make-notation
    JOURNAL_CLUB = "journal_club"  # make-journal-club
    MATH_EXPLAINER = "math_explainer"  # explain-math: the formulas taught from zero
    # The library (app/library/application/catalogue.py)
    CATALOGUE_ENTRY = "catalogue_entry"  # catalogue-document: theme, subjects, facts
    # Pills (docs/PILLS.md §5)
    PILL_SET = "pill_set"  # make-pills → harvested into `pills` (app.pills.application.harvest)
    # The reading PDF's composed edition (compose-reading): one linked document.
    READING_EDITION = "reading_edition"


class Origin(StrEnum):
    HUMAN = "human"
    SKILL = "skill"


class RunMode(StrEnum):
    BATCH = "batch"
    INTERACTIVE = "interactive"


class Tier(StrEnum):
    """Model ladder (D16). Mapped to a runtime's model names in
    `app/distillation/infrastructure/models.py`."""

    EXPLORE = "explore"
    DISTIL = "distil"
    REASON = "reason"


class ModelRuntime(StrEnum):
    """Which agent runs a skill. `claude` is the Claude Code CLI; `cursor` is the Cursor SDK."""

    CLAUDE = "claude"
    CURSOR = "cursor"


class Review(StrEnum):
    DRAFT = "draft"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class AiStep(StrEnum):
    """What to run for a document added as it is (`app.distillation.application.as_is`)."""

    EXPLANATIONS = "explanations"  # figures, code, formulas and tables
    SUMMARIES = "summaries"  # one per chapter
    EVERYTHING = "everything"  # the whole pipeline, up to the concept links


class Effort(StrEnum):
    """How hard the model thinks (`claude --effort`), set per tier (D16)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"

"""What the idea graph links, and how.

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


class ConceptKind(StrEnum):
    CONCEPT = "concept"
    FRAMEWORK = "framework"
    PERSON = "person"
    WORK = "work"
    TERM = "term"
    # Papers: written by link-paper-concepts only (link-concepts keeps the five above).
    METHOD = "method"
    DATASET = "dataset"
    METRIC = "metric"
    TASK = "task"

    @property
    def is_paper_only(self) -> bool:
        """A kind only paper skills propose (`link-paper-concepts`)."""
        return self in _PAPER_CONCEPT_KINDS


_PAPER_CONCEPT_KINDS = frozenset(
    {ConceptKind.METHOD, ConceptKind.DATASET, ConceptKind.METRIC, ConceptKind.TASK}
)


class EntityKind(StrEnum):
    """Endpoints of a polymorphic edge."""

    NODE = "node"
    CONCEPT = "concept"
    ARTIFACT = "artifact"
    DOCUMENT = "document"
    CLAIM = "claim"  # a row of `claims`; the ref id is the claim uuid


class Relation(StrEnum):
    MENTIONS = "mentions"
    DEFINES = "defines"
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    EXTENDS = "extends"
    EXAMPLE_OF = "example_of"
    SAME_AS = "same_as"
    ECHOES = "echoes"  # chapters whose passages say similar things (app.graph.application.semantic)
    CITES = "cites"  # document → document, from paper_references.target_document_id

    @property
    def is_derived(self) -> bool:
        """Computed by Python (from vectors or the bibliography), never proposed by a skill."""
        return self in (Relation.ECHOES, Relation.CITES)


class EdgeStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"

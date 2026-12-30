"""The words of the paper shelf (docs/PAPERS.md §2).

Most mirror a `check` constraint in `supabase/migrations/`; those without a column live in
`nodes.meta` or in skill outputs, and are listed here so every layer names them the same way.
"""

from enum import StrEnum


class PaperMetaSource(StrEnum):
    """Who last wrote a `paper_meta` row."""

    PARSED = "parsed"
    OPENALEX = "openalex"
    GROBID = "grobid"
    HUMAN = "human"


class CitationIntent(StrEnum):
    """Why a paper cites a reference (`paper_references.intent`, classify-citations)."""

    BACKGROUND = "background"
    USES = "uses"
    EXTENDS = "extends"
    COMPARES = "compares"
    CONTRADICTS = "contradicts"


class ClaimKind(StrEnum):
    METHOD = "method"
    RESULT = "result"
    THEORY = "theory"
    DATASET = "dataset"
    BENCHMARK = "benchmark"
    POSITION = "position"


class ClaimStrength(StrEnum):
    MEASURED = "measured"
    ARGUED = "argued"
    SPECULATED = "speculated"


class PaperVerdict(StrEnum):
    """Your one-word verdict next to the stars (`paper_ratings.verdict`, P8)."""

    MUST_READ = "must_read"
    USEFUL = "useful"
    SKIM = "skim"
    SKIP = "skip"


class CandidateStatus(StrEnum):
    SUGGESTED = "suggested"
    QUEUED = "queued"
    DISMISSED = "dismissed"
    INGESTED = "ingested"


class CandidateSource(StrEnum):
    """How a candidate reached the queue (`reading_candidates.sources[].kind`; jsonb, so
    enforced in Python only)."""

    REFERENCE = "reference"  # a shelf paper cites it (backward)
    CITED_BY = "cited_by"  # it cites a shelf paper (forward, OpenAlex)
    RELATED = "related"  # OpenAlex related_works
    SIMILAR = "similar"  # abstract-embedding neighbour of a paper you rated >= 4
    WATCH = "watch"  # new work citing a watched paper
    DISCOVERY = "discovery"  # picked from a Discover digest (docs/DISCOVERY.md)


class SectionRole(StrEnum):
    """`meta.role` of a paper's top-level section (papers.structure)."""

    ABSTRACT = "abstract"
    INTRODUCTION = "introduction"
    RELATED_WORK = "related_work"
    BACKGROUND = "background"
    METHOD = "method"
    EXPERIMENTS = "experiments"
    RESULTS = "results"
    DISCUSSION = "discussion"
    LIMITATIONS = "limitations"
    CONCLUSION = "conclusion"
    REFERENCES = "references"
    APPENDIX = "appendix"
    OTHER = "other"


class ExplainerLevel(StrEnum):
    """simplify-paper `level` param; the `paper_explainer` variant."""

    NEWCOMER = "newcomer"
    PRACTITIONER = "practitioner"
    EXPERT = "expert"


class AssessmentCriterion(StrEnum):
    """assess-paper score criteria (each 1-5)."""

    NOVELTY = "novelty"
    RIGOUR = "rigour"
    EVIDENCE = "evidence"
    CLARITY = "clarity"
    REPRODUCIBILITY = "reproducibility"
    RELEVANCE = "relevance"


class ReproducibilityStatus(StrEnum):
    """assess-paper reproducibility checklist item status."""

    YES = "yes"
    PARTIAL = "partial"
    NO = "no"
    UNKNOWN = "unknown"

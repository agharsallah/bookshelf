"""Closed vocabularies. Each mirrors a `check (... in (...))` constraint in
`supabase/migrations/`; change both in the same commit."""

from enum import StrEnum


class DocumentKind(StrEnum):
    PDF = "pdf"
    EPUB = "epub"
    ARTICLE = "article"


class Genre(StrEnum):
    """What a document is, as opposed to its file format (`DocumentKind`). Papers P1."""

    BOOK = "book"
    PAPER = "paper"
    ARTICLE = "article"


class DocumentStatus(StrEnum):
    """Pipeline state machine (§7)."""

    REGISTERED = "registered"
    PARSING = "parsing"
    PARSE_FAILED = "parse_failed"
    PARSED = "parsed"
    NEEDS_REVIEW = "needs_review"
    ENRICHING = "enriching"
    DISTILLING = "distilling"
    DISTILLED = "distilled"
    INDEXED = "indexed"
    LINKED = "linked"
    DERIVING = "deriving"


class NodeKind(StrEnum):
    PART = "part"
    CHAPTER = "chapter"
    SECTION = "section"
    PARAGRAPH = "paragraph"
    LIST = "list"
    TABLE = "table"
    FIGURE = "figure"
    CODE = "code"
    MATH = "math"
    ASIDE = "aside"
    QUOTE = "quote"

    @property
    def is_container(self) -> bool:
        return self in _CONTAINERS


_CONTAINERS = frozenset({NodeKind.PART, NodeKind.CHAPTER, NodeKind.SECTION})
CONTAINER_KINDS = [k for k in NodeKind if k.is_container]
LEAF_KINDS = [k for k in NodeKind if not k.is_container]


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
    # The library (app/pipeline/catalogue.py)
    CATALOGUE_ENTRY = "catalogue_entry"  # catalogue-document: theme, subjects, facts
    # Pills (docs/PILLS.md §5)
    PILL_SET = "pill_set"  # make-pills → harvested into `pills` (app.pills.harvest)
    # The reading PDF's composed edition (compose-reading): one linked document.
    READING_EDITION = "reading_edition"


class Origin(StrEnum):
    HUMAN = "human"
    SKILL = "skill"


class RunMode(StrEnum):
    BATCH = "batch"
    INTERACTIVE = "interactive"


class Tier(StrEnum):
    """Model ladder (D16). Mapped to a runtime's model names in `app/pipeline/models.py`."""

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
    ECHOES = "echoes"  # chapters whose passages say similar things (app.graph.semantic)
    CITES = "cites"  # document → document, from paper_references.target_document_id

    @property
    def is_derived(self) -> bool:
        """Computed by Python (from vectors or the bibliography), never proposed by a skill."""
        return self in (Relation.ECHOES, Relation.CITES)


class EdgeStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class JobKind(StrEnum):
    PARSE = "parse"
    DESCRIBE_FIGURE = "describe_figure"
    EXPLAIN_CODE = "explain_code"
    DESCRIBE_MATH = "describe_math"
    EXPLAIN_TABLE = "explain_table"
    SUMMARIZE = "summarize"
    DISTIL_SECTION = "distil_section"
    DISTIL_CHAPTER = "distil_chapter"
    BRIEF = "brief"
    STRUCTURE_NOTE = "structure_note"
    EMBED = "embed"
    LINK_CONCEPTS = "link_concepts"
    DERIVE = "derive"
    EXPORT = "export"
    NARRATE = "narrate"
    GRADE_RECALL = "grade_recall"
    # Papers (docs/PAPERS.md §3-§5). Stage skills: the kind picks the skill package.
    DISTIL_PAPER_SECTION = "distil_paper_section"  # distil-paper-section → chapter_distillation
    DISSECT_PAPER = "dissect_paper"  # dissect-paper → paper_card (replaces `brief`)
    LINK_PAPER_CONCEPTS = "link_paper_concepts"  # link-paper-concepts → concept_links
    # Python jobs (some run a utility skill inline, like grade_recall).
    PAPER_STRUCTURE = "paper_structure"  # roles, paper_meta, bibliography, in-text cites
    PAPER_ENRICH = "paper_enrich"  # OpenAlex metadata
    PAPER_CANDIDATES = "paper_candidates"  # rebuild + score reading_candidates
    PAPER_WATCH = "paper_watch"  # new works citing watched papers → candidates
    PAPER_FETCH = "paper_fetch"  # download a candidate's open-access PDF and ingest it
    RELATE_CLAIMS = "relate_claims"  # relate-claims utility skill → claim ↔ claim edges
    RECOMMEND_NEXT = "recommend_next"  # recommend-next utility skill → candidate reasons
    SYNTHESIZE_PAPERS = "synthesize_papers"  # synthesize-papers utility skill → paper_syntheses
    # Builds (docs/BUILDS.md): plan with a utility skill, then an agentic CLI run.
    BUILD_PLAN = "build_plan"  # plan-build utility skill → builds.plan
    BUILD_RUN = "build_run"  # agents/build-from-paper in a fresh repo (own runner)
    # Pills (docs/PILLS.md §4): a document's pills recomputed from its artifacts.
    HARVEST_PILLS = "harvest_pills"
    # Discover (docs/DISCOVERY.md §2): the three stages of a run, then interest tuning.
    DISCOVERY_COLLECT = "discovery_collect"  # sources → discovery_papers, discovery_signals
    DISCOVERY_RANK = "discovery_rank"  # score, triage-papers, select → discovery_picks
    DISCOVERY_WRITE = "discovery_write"  # overview-paper per pick, write-digest → the digest
    TUNE_INTERESTS = "tune_interests"  # tune-interests utility skill → a proposed change
    EXPLAIN_PICK = "explain_pick"  # explain-, draw- or ask-paper → discovery_explanations
    REFRESH_PICK = "refresh_pick"  # overview-paper or relate-paper again, for one paper
    GRADE_ANSWER = "grade_answer"  # grade-answer → discovery_answers
    REFRESH_NEWS = "refresh_news"  # write-news alone → the news of today's digest
    # The glossary (docs/GLOSSARY.md): explain-words over papers not read yet → glossary_terms
    EXPLAIN_WORDS = "explain_words"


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


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"


# Papers (docs/PAPERS.md §2): vocabularies of the paper tables.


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


# Paper vocabularies without a DB column: they live in `nodes.meta` or in skill outputs
# (the skill schema enforces them), listed here so every layer names them the same way.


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


class AiStep(StrEnum):
    """What to run for a document added as it is (`app.pipeline.as_is`)."""

    EXPLANATIONS = "explanations"  # figures, code, formulas and tables
    SUMMARIES = "summaries"  # one per chapter
    EVERYTHING = "everything"  # the whole pipeline, up to the concept links

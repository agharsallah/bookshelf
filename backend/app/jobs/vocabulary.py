"""The kinds of background work, and the states a job goes through.

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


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


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"

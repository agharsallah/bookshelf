"""The stages a document goes through (§7): their order, what runs first, and which elements
get an explanation of their own (§8).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.jobs.vocabulary import JobKind
from app.library.domain.structure.text import is_prose_grid
from app.library.domain.vocabulary import DocumentStatus, NodeKind

if TYPE_CHECKING:
    from app.models import Node

ELEMENT_KINDS = frozenset(
    {JobKind.DESCRIBE_FIGURE, JobKind.EXPLAIN_CODE, JobKind.DESCRIBE_MATH, JobKind.EXPLAIN_TABLE}
)

# Lower runs first: element explanations feed section notes, notes feed chapters, ...
PRIORITY: dict[JobKind, int] = {
    JobKind.DESCRIBE_FIGURE: 40,
    JobKind.EXPLAIN_CODE: 40,
    JobKind.DESCRIBE_MATH: 40,
    JobKind.EXPLAIN_TABLE: 40,
    JobKind.SUMMARIZE: 60,
    JobKind.DISTIL_SECTION: 80,
    JobKind.DISTIL_CHAPTER: 90,
    JobKind.BRIEF: 100,
    JobKind.EMBED: 110,
    JobKind.LINK_CONCEPTS: 120,
    # Papers (app.papers.application.profile): structure, then the unit, card and link stages.
    JobKind.PAPER_STRUCTURE: 30,
    JobKind.DISTIL_PAPER_SECTION: 80,
    JobKind.DISSECT_PAPER: 100,
    JobKind.LINK_PAPER_CONCEPTS: 120,
}

# The in-depth book guide reads what the brief reads; it runs as a `derive` job, right after.
GUIDE_SKILL = "write-guide"

GUIDE_PRIORITY = PRIORITY[JobKind.BRIEF] + 5

# Statuses in which nothing advances: not parsed yet, or the outline waits for a human.
BLOCKED = frozenset(
    {
        DocumentStatus.REGISTERED,
        DocumentStatus.PARSING,
        DocumentStatus.PARSE_FAILED,
        DocumentStatus.NEEDS_REVIEW,
    }
)

# Status only moves forward along this order (re-runs never drag a document back).
RANK: dict[DocumentStatus, int] = {
    DocumentStatus.PARSED: 0,
    DocumentStatus.ENRICHING: 1,
    DocumentStatus.DISTILLING: 2,
    DocumentStatus.DISTILLED: 3,
    DocumentStatus.INDEXED: 4,
    DocumentStatus.LINKED: 5,
    DocumentStatus.DERIVING: 5,
}

_TABLE_ROWS_WITHOUT_EXPLANATION = 6


def element_job(node: Node) -> JobKind | None:
    meta = node.meta
    if node.kind is NodeKind.FIGURE:
        return JobKind.DESCRIBE_FIGURE
    if node.kind is NodeKind.CODE:
        return JobKind.EXPLAIN_CODE
    if node.kind is NodeKind.MATH and not meta.get("inline"):
        return JobKind.DESCRIBE_MATH
    if node.kind is NodeKind.TABLE:
        table = found if isinstance(found := meta.get("table"), dict) else {}
        rows = meta.get("rows") or table.get("rows") or []
        header = meta.get("header") or table.get("header") or []
        if is_prose_grid(header, rows):
            return None  # prose the extractor cut into cells: nothing to compare
        if len(rows) > _TABLE_ROWS_WITHOUT_EXPLANATION or not meta.get("caption"):
            return JobKind.EXPLAIN_TABLE
    return None


ON_ARRIVAL = "as_is"  # `embed` payload key: indexed on arrival, before any AI step

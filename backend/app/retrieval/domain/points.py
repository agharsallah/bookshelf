"""What the index holds of a document: one point per passage and per part of each artifact."""

import hashlib
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.distillation.domain.hashing import canonical_json
from app.distillation.domain.render_markdown import body_blocks
from app.distillation.domain.vocabulary import ArtifactType
from app.library.domain.tree import Tree
from app.library.domain.vocabulary import NodeKind
from app.retrieval.domain.parts import block_text, parts_of

if TYPE_CHECKING:
    from app.models import Artifact, Document, Node

NAMESPACE = uuid.UUID("6f1c2d4e-8a1b-5c3d-9e7f-b00c5e1f0a11")

# BM25 `avg_len` per collection, in words (see `embedding`): blocks are paragraphs,
# distillation points are the parts of artifact bodies (`parts.PART_WORDS` at most).
BLOCKS_AVG_LEN = 80.0

DISTILLATIONS_AVG_LEN = 200.0

PAYLOAD_TEXT_MAX = 4000  # chars kept on the point for snippets and reranking

# Artifact types indexed into `distillations`: prose a reader would search. Outline
# overrides, concept links and study aids (quiz, flashcards) are not knowledge claims.
INDEXED_TYPES = frozenset(
    {
        ArtifactType.CHAPTER_SUMMARY,
        ArtifactType.BOOK_SUMMARY,
        ArtifactType.SECTION_NOTE,
        ArtifactType.CHAPTER_DISTILLATION,
        ArtifactType.BOOK_BRIEF,
        ArtifactType.BOOK_GUIDE,
        ArtifactType.FIGURE_DESCRIPTION,
        ArtifactType.CODE_EXPLANATION,
        ArtifactType.MATH_DESCRIPTION,
        ArtifactType.TABLE_EXPLANATION,
        ArtifactType.STRUCTURED_NOTE,
        ArtifactType.QUOTE_SET,
        ArtifactType.FAQ,
        ArtifactType.GLOSSARY,
        ArtifactType.PAPER_CARD,  # papers: the card is the paper's brief
        ArtifactType.PAPER_EXPLAINER,
        ArtifactType.PAPER_ASSESSMENT,  # app.papers.domain.render_study flattens these four
        ArtifactType.PAPER_REVIEW,
        ArtifactType.NOTATION_TABLE,
        ArtifactType.JOURNAL_CLUB,
        ArtifactType.MATH_EXPLAINER,  # app.papers.domain.render_math
    }
)

_CHAPTER_NO = re.compile(r"(\d+)$")


@dataclass(frozen=True, slots=True)
class PointSpec:
    id: str
    text: str
    payload: dict[str, Any]

    @property
    def content_hash(self) -> str:
        return str(self.payload["content_hash"])


def block_point_id(document_id: uuid.UUID, anchor: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"block:{document_id}:{anchor}"))


def distillation_point_id(
    document_id: uuid.UUID,
    anchor: str | None,
    kind: ArtifactType,
    note_id: uuid.UUID | None,
    part: int = 0,
) -> str:
    key = f"distillation:{document_id}:{anchor or ''}:{kind.value}"
    if note_id:
        key = f"{key}:{note_id}"
    return str(uuid.uuid5(NAMESPACE, f"{key}:part{part}" if part else key))


def content_hash(text: str, avg_len: float) -> str:
    raw = canonical_json({"text": text, "avg_len": avg_len})
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _table_text(meta: dict[str, Any]) -> list[str]:
    nested = meta.get("table")
    table: dict[str, Any] = nested if isinstance(nested, dict) else meta
    header = table.get("header") or []
    rows = table.get("rows") or []
    lines = [" | ".join(str(c) for c in header)] if header else []
    lines += [" | ".join(str(c) for c in row) for row in rows if isinstance(row, list)]
    return lines


def node_text(node: "Node") -> str:
    """A leaf as plain text: caption, body, and table cells or LaTeX where present."""
    meta = node.meta or {}
    parts = [meta["caption"]] if isinstance(meta.get("caption"), str) else []
    if node.text:
        parts.append(node.text)
    if node.kind is NodeKind.TABLE:
        parts += _table_text(meta)
    if isinstance(meta.get("latex"), str):
        parts.append(meta["latex"])
    return "\n".join(p.strip() for p in parts if p and p.strip())


def flatten_body(body: dict[str, Any]) -> str:
    """An artifact body as plain text: walk its render blocks, keep every text-bearing
    field (headings, spans, terms, captions) in reading order."""
    return block_text(body_blocks(body))


def _chapter_no(tree: Tree, node: "Node") -> int | None:
    chapter = tree.chapter_of(node)
    if chapter is None:
        return None
    match = _CHAPTER_NO.search(chapter.anchor.split("/")[0])
    return int(match.group(1)) if match else None


def block_points(tree: Tree, *, model_id: str) -> list[PointSpec]:
    """One point per visible leaf with text."""
    document = tree.document
    specs = []
    for node in tree.leaves():
        text = node_text(node)
        if not text:
            continue
        ancestors = tree.ancestors(node)
        payload = {
            "document_id": str(document.id),
            "anchor": node.anchor,
            "chapter_no": _chapter_no(tree, node),
            "section_path": [a.anchor for a in reversed(ancestors)],
            "kind": node.kind.value,
            "tags": list(document.tags),
            "char_len": len(text),
            "model_id": model_id,
            "heading": next((a.heading for a in ancestors if a.heading), None),
            "page": node.page_from,
            "text": text[:PAYLOAD_TEXT_MAX],
            "content_hash": content_hash(text, BLOCKS_AVG_LEN),
        }
        specs.append(PointSpec(block_point_id(document.id, node.anchor), text, payload))
    return specs


def level_of(tree: Tree, anchor: str | None, note_id: uuid.UUID | None) -> str:
    """`document`, a container kind (`part`/`chapter`/`section`), `block`, or `note`."""
    if note_id is not None:
        return "note"
    if anchor is None:
        return "document"
    node = tree.by_anchor.get(anchor)
    if node is None:
        return "block"
    return node.kind.value if node.kind.is_container else "block"


def _artifact_tags(document: "Document", artifact: "Artifact") -> list[str]:
    extra = artifact.body.get("tags")
    own = [t for t in extra if isinstance(t, str)] if isinstance(extra, list) else []
    return sorted({*document.tags, *own})


def distillation_points(
    tree: Tree, artifacts: Sequence["Artifact"], *, model_id: str
) -> list[PointSpec]:
    """One point per part of each artifact, each opened by the artifact's heading."""
    document = tree.document
    specs = []
    for artifact in artifacts:
        scope = tree.by_anchor.get(artifact.anchor) if artifact.anchor else None
        heading = (scope.heading if scope else None) or (
            document.title if artifact.anchor is None else None
        )
        shared = {
            "document_id": str(document.id),
            "anchor": artifact.anchor,
            "type": artifact.type.value,
            "level": level_of(tree, artifact.anchor, artifact.note_id),
            "tags": _artifact_tags(document, artifact),
            "review": artifact.review.value,
            "model_id": model_id,
            "artifact_id": str(artifact.id),
            "heading": heading,
        }
        for number, part in enumerate(parts_of(artifact.body)):
            text = f"{heading}\n{part.text}" if heading else part.text
            payload = {
                **shared,
                "part": number,
                "text": text[:PAYLOAD_TEXT_MAX],
                "content_hash": content_hash(text, DISTILLATIONS_AVG_LEN),
            }
            point_id = distillation_point_id(
                document.id, artifact.anchor, artifact.type, artifact.note_id, number
            )
            specs.append(PointSpec(point_id, text, payload))
    return specs


def document_payload(document: "Document") -> dict[str, Any]:
    """The `documents` point: metadata only, joined in by `with_lookup`."""
    return {
        "document_id": str(document.id),
        "slug": document.slug,
        "title": document.title,
        "authors": list(document.authors),
        "year": document.year,
        "tags": list(document.tags),
        "kind": document.kind.value,
    }

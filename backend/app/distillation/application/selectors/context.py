"""What every selector works from: the scope it was asked about, and the pieces they share."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from app.distillation.application import artifacts
from app.distillation.domain.bodies import count_words, plain_text
from app.distillation.domain.selection import Selection, SelectorError
from app.distillation.domain.vocabulary import ArtifactType, Review
from app.library.domain.tree import Tree, document_envelope, scope_envelope
from app.models import Artifact, Concept, Document, Node, Note

_MAX_CONCEPTS = 500


@dataclass(frozen=True, slots=True)
class Context:
    session: Session
    tree: Tree
    node: Node | None  # None = whole document
    note: Note | None
    media_dir: Path
    section_scope: bool = False  # a section-scope skill: a chapter with sections = its intro

    def leaves(self) -> list[Node]:
        """The leaves this scope covers (rank-isolated for section-scope skills)."""
        if self.section_scope and self.node is not None:
            return self.tree.scope_leaves(self.node)
        return self.tree.leaves(self.node)

    def base(self) -> dict[str, Any]:
        return {
            "document": document_envelope(self.tree.document),
            "scope": scope_envelope(self.tree, self.node),
        }

    def source_words(self, node: Node | None = None) -> int:
        leaves = self.tree.leaves(node) if node is not None else self.leaves()
        return sum(count_words(n.text or "") for n in leaves)

    def selection(self, extra: dict[str, Any], **kwargs: Any) -> Selection:
        inputs = {**self.base(), **extra}
        return Selection(
            inputs=inputs,
            source_words=kwargs.pop("source_words", self.source_words()),
            valid_anchors=self.tree.anchors,
            visible_anchors=self.visible_anchors(inputs),
            **kwargs,
        )

    def visible_anchors(self, inputs: dict[str, Any]) -> frozenset[str]:
        """The scope's subtree, plus every anchor the inputs mention (any string value)."""
        known = self.tree.anchors
        if self.node is None:
            return known
        subtree = {self.node.anchor, *(n.anchor for n in self.tree.walk(self.node))}
        return frozenset(subtree | {s for s in _strings(inputs) if s in known})

    def require_node(self) -> Node:
        if self.node is None:
            raise SelectorError("this selector needs an anchor")
        return self.node


def _strings(value: Any) -> Iterator[str]:
    """Every string in a JSON value, keys excluded."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child)


def _in_scope(anchor: str | None, scope: Node | None) -> bool:
    if scope is None:
        return True
    return anchor is not None and (anchor == scope.anchor or anchor.startswith(scope.anchor + "/"))


def element_explanations(
    ctx: Context, scope: Node | None, only: set[str] | None = None
) -> list[dict[str, Any]]:
    """Element explanations under `scope` (restricted to the anchors in `only`, if given)."""
    order = {n.anchor: i for i, n in enumerate(ctx.tree.walk())}
    chosen = artifacts.preferred(ctx.session, ctx.tree.document.id, artifacts.ELEMENT_TYPES)
    found = [
        a
        for a in chosen.values()
        if _in_scope(a.anchor, scope)
        and a.anchor in order
        and (only is None or a.anchor in only)
        and artifacts.is_consumable(a)
    ]
    found.sort(key=lambda a: (order[a.anchor or ""], a.type.value))
    return [
        {"anchor": a.anchor, "takeaway": a.body.get("takeaway"), "blocks": a.body.get("blocks", [])}
        for a in found
    ]


def concepts(session: Session) -> list[dict[str, Any]]:
    rows = session.exec(
        select(Concept)
        .where(col(Concept.merged_into).is_(None))
        .order_by(col(Concept.canonical))
        .limit(_MAX_CONCEPTS)
    ).all()
    return [
        {"canonical": c.canonical, "aliases": list(c.aliases), "kind": c.kind.value} for c in rows
    ]


def shelf(session: Session, document_id: uuid.UUID) -> list[dict[str, Any]]:
    """Other documents' brief theses, for read-next pointers and cross-book links."""
    rows = session.exec(
        select(Artifact)
        .where(
            Artifact.type == ArtifactType.BOOK_BRIEF,
            Artifact.document_id != document_id,
            Artifact.review != Review.REJECTED,
        )
        .order_by(col(Artifact.version))
    ).all()
    briefs = artifacts.pick_preferred(rows, lambda row: row.document_id)
    shelf = []
    for doc_id, brief in briefs.items():
        doc = session.get(Document, doc_id)
        sections = brief.body.get("sections", [])
        thesis = next((s for s in sections if isinstance(s, dict) and s.get("key") == "thesis"), {})
        if doc is not None:
            shelf.append({**document_envelope(doc), "thesis": plain_text(thesis)})
    shelf.sort(key=lambda d: d["slug"])
    return shelf


def distillation_item(node: Node, artifact: Artifact) -> dict[str, Any]:
    return {"anchor": node.anchor, "heading": node.heading, "body": artifact.body}

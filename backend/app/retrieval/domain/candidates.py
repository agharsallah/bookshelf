"""What a search ranks: candidates, the best part of a long note, and how many to ask for."""

from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

DISTILLATIONS_PER_DOC = 3

PREFETCH_CAP = 1000


@dataclass(frozen=True, slots=True)
class Candidate:
    """One vector hit before reranking."""

    kind: Literal["distillation", "block"]
    document_id: str
    payload: dict[str, Any]
    fused: float

    @property
    def text(self) -> str:
        return str(self.payload.get("text") or "")


def prefetch_limit(groups: int, per_document: int) -> int:
    return min(PREFETCH_CAP, max(groups, 1) * per_document)


def best_parts(candidates: list[Candidate]) -> list[Candidate]:
    """The first (best) part of each artifact, up to `DISTILLATIONS_PER_DOC` per document."""
    kept: list[Candidate] = []
    seen: set[str] = set()
    per_document: Counter[str] = Counter()
    for candidate in candidates:
        artifact = str(candidate.payload.get("artifact_id"))
        if artifact in seen or per_document[candidate.document_id] >= DISTILLATIONS_PER_DOC:
            continue
        seen.add(artifact)
        per_document[candidate.document_id] += 1
        kept.append(candidate)
    return kept


def scopes_of(candidates: list[Candidate]) -> dict[str, set[str] | None]:
    """Per document: the anchors its distillation hits cover (None = the whole document)."""
    scopes: dict[str, set[str] | None] = {}
    for candidate in candidates:
        anchor = candidate.payload.get("anchor")
        current = scopes.get(candidate.document_id, set())
        if anchor is None or current is None:
            scopes[candidate.document_id] = None
        else:
            scopes[candidate.document_id] = current | {str(anchor)}
    return scopes

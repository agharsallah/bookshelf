"""The shelf's passages and their nearest neighbours, by vector."""

import uuid
from collections.abc import Iterator
from typing import Any

from qdrant_client import QdrantClient, models

from app.core.config import get_settings
from app.graph.domain.tuning import Tuning
from app.graph.infrastructure.nearest import Neighbours, Passages
from app.retrieval.infrastructure.client import Collection, collection_name
from app.retrieval.infrastructure.collections import DENSE

MATRIX_LIMIT = 10

MATRIX_CAP = 50_000  # beyond this the matrix samples: see `echo_pairs`

BATCH = 32


def long_enough(tuning: Tuning) -> models.Filter:
    outside = models.FieldCondition(
        key="document_id", match=models.MatchAny(any=list(tuning.without))
    )
    return models.Filter(
        must=[models.FieldCondition(key="char_len", range=models.Range(gte=tuning.min_chars))],
        must_not=[outside] if tuning.without else None,
    )


def stored_passages(client: QdrantClient, tuning: Tuning) -> Passages | None:
    """The long-enough blocks, when the store is embedded; a server compares them itself."""
    if get_settings().qdrant_url is not None:
        return None
    where = long_enough(tuning)
    return Passages(client, collection_name(Collection.BLOCKS), using=DENSE, where=where)


def neighbour_pairs(
    client: QdrantClient, count: int, tuning: Tuning, passages: Passages | None
) -> Iterator[tuple[str, str, float]]:
    if passages is not None:
        for a, near in passages.of_each_other(MATRIX_LIMIT).items():
            yield from ((a, b, score) for b, score in near)
        return
    matrix = client.search_matrix_pairs(
        collection_name(Collection.BLOCKS),
        query_filter=long_enough(tuning),
        sample=min(count, MATRIX_CAP),
        limit=MATRIX_LIMIT,
        using=DENSE,
        timeout=120,
    )
    yield from ((str(p.a), str(p.b), float(p.score)) for p in matrix.pairs)


def nearest_blocks(
    client: QdrantClient, queries: list[list[float]], tuning: Tuning, passages: Passages | None
) -> list[Neighbours]:
    limit = tuning.paraphrase_candidates
    if passages is not None:
        return passages.nearest(queries, limit)
    found: list[Neighbours] = []
    for start in range(0, len(queries), BATCH):
        responses = client.query_batch_points(
            collection_name(Collection.BLOCKS),
            requests=[
                models.QueryRequest(
                    query=vector, using=DENSE, filter=long_enough(tuning), limit=limit
                )
                for vector in queries[start : start + BATCH]
            ],
        )
        found += [[(str(p.id), float(p.score)) for p in r.points] for r in responses]
    return found


def passage_addresses(client: QdrantClient, tuning: Tuning) -> Iterator[tuple[str, uuid.UUID, str]]:
    """(point id, document, anchor) of every long-enough passage."""
    offset: Any = None
    while True:
        points, offset = client.scroll(
            collection_name(Collection.BLOCKS),
            scroll_filter=long_enough(tuning),
            limit=512,
            offset=offset,
            with_payload=["document_id", "anchor"],
        )
        for point in points:
            payload = point.payload or {}
            try:
                document_id = uuid.UUID(str(payload.get("document_id")))
            except ValueError:
                continue
            if anchor := str(payload.get("anchor") or ""):
                yield str(point.id), document_id, anchor
        if offset is None:
            return

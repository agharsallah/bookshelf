"""`FastEmbedEmbedder.dense` keeps the model's memory small without changing its answers."""

from collections.abc import Iterator
from itertools import batched
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.core.config import Environment, Settings
from app.retrieval.application.warm import worth_warming
from app.retrieval.infrastructure.embedding import DENSE_BATCH, FastEmbedEmbedder


class RecordingModel:
    """Stands in for FastEmbed: a text's vector is its length; keeps the batches it was given."""

    def __init__(self) -> None:
        self.batches: list[tuple[str, ...]] = []

    def embed(self, documents: list[str], batch_size: int = 256) -> Iterator[list[float]]:
        for batch in batched(documents, batch_size):
            self.batches.append(batch)
            yield from ([float(len(text))] for text in batch)


def _embedder() -> tuple[FastEmbedEmbedder, RecordingModel]:
    embedder, model = FastEmbedEmbedder(), RecordingModel()
    embedder._dense = cast(Any, model)
    return embedder, model


def test_vectors_come_back_in_the_order_of_the_texts() -> None:
    embedder, _ = _embedder()
    lengths = [900, 3, 50, 3, 4000, 1, *range(20, 0, -1)]
    assert embedder.dense(["x" * n for n in lengths]) == [[float(n)] for n in lengths]


def test_one_long_text_is_not_read_with_many_short_ones() -> None:
    embedder, model = _embedder()
    embedder.dense(["x" * 4000, *["short"] * 63])
    assert max(len(batch) for batch in model.batches) <= DENSE_BATCH
    padded = sum(len(batch) * max(map(len, batch)) for batch in model.batches)
    assert padded <= DENSE_BATCH * 4000 + 64 * len("short")


def test_no_texts_need_no_vectors() -> None:
    assert _embedder()[0].dense([]) == []


class RecordingReranker:
    """Scores a passage by its length and remembers the batches it was given."""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def rerank(self, query: str, docs: list[str], *, batch_size: int) -> Iterator[float]:
        for start in range(0, len(docs), batch_size):
            batch = docs[start : start + batch_size]
            self.batches.append(batch)
            yield from (float(len(d)) for d in batch)


def test_reranking_scores_each_passage_in_place_without_padding_short_ones():
    embedder, model = FastEmbedEmbedder(), RecordingReranker()
    embedder._reranker = model  # type: ignore[assignment]
    docs = ["x" * (2000 if i % 10 == 0 else 100 + i) for i in range(60)]

    scores = embedder.rerank("q", docs)

    assert scores == [float(len(d)) for d in docs]
    padded = sum(len(b) * max(map(len, b)) for b in model.batches)
    assert padded < 0.4 * len(docs) * 2000


def test_a_query_is_embedded_once_for_the_library_and_the_digests():
    embedder = FastEmbedEmbedder()
    asked: list[str] = []

    def query_embed(text: str) -> Iterator[list[float]]:
        asked.append(text)
        yield [1.0, 2.0]

    embedder._dense = SimpleNamespace(query_embed=query_embed)  # type: ignore[assignment]

    assert embedder.dense_query("stocks") == embedder.dense_query("stocks") == [1.0, 2.0]
    assert asked == ["stocks"]


@pytest.mark.parametrize(
    ("environment", "vector_search", "warms"),
    [("production", True, True), ("production", False, False), ("local", True, False)],
)
def test_only_a_deployment_that_searches_loads_the_models_ahead(
    environment: str, vector_search: bool, warms: bool
):
    settings = Settings.model_construct(
        environment=Environment(environment), vector_search=vector_search
    )
    assert worth_warming(settings) is warms

"""Nearest passages, for many questions at once, in the embedded vector store.

A Qdrant server answers these in its index. The embedded store has none: it tests every
block's payload in Python for each question, so asking for the neighbours of every block of a
shelf takes time with its square. Here the vectors are read once and compared as matrices,
which finds the same neighbours in seconds. NumPy comes with `qdrant-client`.
"""

from collections.abc import Sequence
from typing import Any

import numpy as np
from qdrant_client import QdrantClient, models

PAGE = 2048
CHUNK = 512  # questions compared at a time: keeps the score matrix small

Neighbours = list[tuple[str, float]]  # point id, cosine; best first


class Passages:
    """The vectors of the points that pass a filter."""

    def __init__(
        self, client: QdrantClient, collection: str, *, using: str, where: models.Filter
    ) -> None:
        self.ids: list[str] = []
        rows: list[Any] = []
        offset: Any = None
        while True:
            points, offset = client.scroll(
                collection,
                scroll_filter=where,
                limit=PAGE,
                offset=offset,
                with_payload=False,
                with_vectors=[using],
            )
            for point in points:
                vector = point.vector
                if isinstance(vector, dict) and using in vector:
                    self.ids.append(str(point.id))
                    rows.append(np.asarray(vector[using], dtype=np.float32))
            if offset is None:
                break
        self._matrix = _unit(np.stack(rows)) if rows else np.zeros((0, 0), dtype=np.float32)

    def nearest(self, questions: Sequence[Sequence[float]], limit: int) -> list[Neighbours]:
        if not self.ids or not questions:
            return [[] for _ in questions]
        return self._best(_unit(np.asarray(questions, dtype=np.float32)), limit, own=False)

    def of_each_other(self, limit: int) -> dict[str, Neighbours]:
        """Every passage's nearest others."""
        if len(self.ids) < 2:
            return {}
        return dict(zip(self.ids, self._best(self._matrix, limit, own=True), strict=True))

    def _best(self, questions: Any, limit: int, *, own: bool) -> list[Neighbours]:
        """`own`: the questions are the passages, and none is its own neighbour."""
        count = min(limit, len(self.ids) - own)
        found: list[Neighbours] = []
        for start in range(0, len(questions), CHUNK):
            scores = questions[start : start + CHUNK] @ self._matrix.T
            rows = np.arange(len(scores))
            if own:
                scores[rows, start + rows] = -np.inf
            top = np.argpartition(-scores, count - 1, axis=1)[:, :count]
            for row, columns in zip(scores, top, strict=True):
                ordered = columns[np.argsort(-row[columns], kind="stable")]
                found.append([(self.ids[i], float(row[i])) for i in ordered])
        return found


def _unit(rows: Any) -> Any:
    lengths = np.linalg.norm(rows, axis=1, keepdims=True)
    return rows / np.where(lengths == 0, 1, lengths)

"""A minute of attention: what a report may say, and how two reports of one minute add up."""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.shared.errors import InvalidInputError
from app.study.domain.vocabulary import Surface

MAX_AGE = timedelta(days=7)

CLOCK_SKEW = timedelta(minutes=5)

MINUTE_SECONDS = 60


@dataclass(frozen=True, slots=True)
class Report:
    at: datetime
    surface: Surface
    seconds: int
    document: str | None = None  # uuid or slug
    unit: str = ""
    anchor: str = ""
    detail: str = ""


Key = tuple[datetime, Surface, uuid.UUID | None, str, str, str]


def _minute(at: datetime) -> datetime:
    return at.astimezone(UTC).replace(second=0, microsecond=0)


def check_time(reports: Sequence[Report], now: datetime) -> None:
    for i, report in enumerate(reports):
        if report.at.tzinfo is None:
            raise InvalidInputError("`at` needs a timezone.", field=f"body.entries.{i}.at")
        if not now - MAX_AGE <= report.at <= now + CLOCK_SKEW:
            raise InvalidInputError(
                "`at` must lie within the last 7 days.", field=f"body.entries.{i}.at"
            )


def merge(reports: Sequence[Report], ids: dict[str, uuid.UUID]) -> dict[Key, int]:
    """Sum reports per row: one statement may not upsert the same row twice."""
    merged: dict[Key, int] = defaultdict(int)
    for r in reports:
        doc_id = None
        if r.document is not None:
            doc_id = ids.get(r.document)
            if doc_id is None:
                continue
        key = (_minute(r.at), r.surface, doc_id, r.unit, r.anchor, r.detail)
        merged[key] = min(MINUTE_SECONDS, merged[key] + r.seconds)
    return merged

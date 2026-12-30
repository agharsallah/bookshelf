"""Which kinds of job a worker takes, from its command line and the settings."""

import argparse
import logging

from app.jobs.vocabulary import JobKind

logger = logging.getLogger(__name__)


def parse_kinds(value: str) -> list[JobKind]:
    try:
        return [JobKind(item.strip()) for item in value.split(",") if item.strip()]
    except ValueError as exc:
        choices = ", ".join(k.value for k in JobKind)
        raise argparse.ArgumentTypeError(f"{exc}; choose from {choices}") from None


def kind_filters(
    only: list[JobKind] | None, exclude: list[JobKind], *, qdrant_embedded: bool
) -> tuple[list[JobKind] | None, list[JobKind]]:
    """The CLI's `(only, exclude)`, plus `embed` excluded when the API owns embedded Qdrant,
    and `narrate` and `build_run`, which the API runs one at a time (`app.jobs.narration`,
    `app.jobs.build_runner`).

    An explicit `--kinds embed` (or `narrate`, `build_run`) wins: e.g. a one-off rebuild
    while the API is down.
    """
    for own_slot in (JobKind.NARRATE, JobKind.BUILD_RUN):
        if own_slot not in (only or []) and own_slot not in exclude:
            exclude = [*exclude, own_slot]
    if qdrant_embedded and JobKind.EMBED not in (only or []) and JobKind.EMBED not in exclude:
        exclude = [*exclude, JobKind.EMBED]
        logger.warning(
            "Skipping embed jobs: Qdrant is embedded (BOOKSHELF_QDRANT_URL unset) and its "
            "directory lock belongs to the API, which runs embed jobs itself. Set "
            "BOOKSHELF_QDRANT_URL to a server to embed here, or pass --kinds embed."
        )
    return only, exclude

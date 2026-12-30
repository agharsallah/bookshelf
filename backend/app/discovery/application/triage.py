"""Grade papers from their abstracts with `triage-papers` (docs/DISCOVERY.md X3, §6).

The model sees the reader's topics and goals and, per paper, title, abstract, categories and
venue. It never sees upvotes, stars or citations: those are scored by Python, and would sway it.
"""

import logging
from collections.abc import Sequence
from itertools import batched
from typing import Any

from sqlmodel import Session

from app.db.session import release
from app.discovery.application.activity import Activity
from app.discovery.application.skillrun import (
    Metered,
    discovery_skill,
    id_problems,
    raise_if_limit,
    run_skill,
    short_ids,
    version_tag,
)
from app.discovery.domain.interests import Interests
from app.discovery.domain.paper import GRADES
from app.distillation.application.model_runner import ModelRunner, OutputError, RunnerError
from app.models import DiscoveryPaper

logger = logging.getLogger(__name__)

SKILL_NAME = "triage-papers"
BATCH = 10
MAX_ABSTRACT = 4000  # characters; a few OpenAlex "abstracts" are whole introductions


def triage(
    session: Session,
    papers: Sequence[DiscoveryPaper],
    interests: Interests,
    *,
    runner: ModelRunner,
    activity: Activity | None = None,
) -> int | None:
    """Grade the papers that have no grades from the current skill version yet; stores
    `triage`, `triage_version` and `is_survey` on each row and commits per batch.
    Returns the tokens spent.

    A batch without a usable reply, or refused by the model, stays ungraded and the next one
    goes on; when no paper at all could be graded the last failure is raised. A paper without
    an abstract is not graded: there is nothing to read."""
    skill = discovery_skill(SKILL_NAME)
    tag = version_tag(skill)
    waiting = [p for p in papers if p.abstract and (p.triage is None or p.triage_version != tag)]
    topics = [{"name": t.name, "description": t.description} for t in interests.topics]
    goals = [g.model_dump() for g in interests.goals]
    meter = Metered(runner)
    refused: RunnerError | None = None
    done = len(papers) - len(waiting)
    if activity:
        activity.step("grading", done=done, total=len(papers))
    for batch in batched(waiting, BATCH):
        if activity:
            activity.advance(done, detail=batch[0].title)
        done += len(batch)
        by_id = dict(zip(short_ids(len(batch)), batch, strict=True))

        def every_paper_once(
            output: dict[str, Any], ids: Sequence[str] = tuple(by_id)
        ) -> list[str]:
            return id_problems([entry["id"] for entry in output["papers"]], ids)

        inputs = {
            "topics": topics,
            "goals": goals,
            "papers": [_shown(i, p) for i, p in by_id.items()],
        }
        try:
            output = run_skill(session, skill, inputs, runner=meter, must=every_paper_once)
        except OutputError as exc:
            logger.warning(
                "A triage batch stays ungraded", extra={"papers": len(batch), "error": str(exc)}
            )
            continue
        except RunnerError as exc:
            raise_if_limit(exc)
            refused = exc
            logger.warning(
                "A triage batch was refused", extra={"papers": len(batch), "error": str(exc)}
            )
            continue
        for entry in output["papers"]:
            _store(session, by_id[entry["id"]], entry, tag)
        release(session)  # commits, and keeps the other rows loaded for the next batch
        if activity:
            activity.graded([(by_id[e["id"]].title, e) for e in output["papers"]])
            activity.advance(done)
    if refused is not None and not any(p.triage_version == tag for p in papers):
        raise refused  # not one bad batch: the model cannot be reached
    return meter.tokens


def _shown(short_id: str, paper: DiscoveryPaper) -> dict[str, Any]:
    return {
        "id": short_id,
        "title": paper.title,
        "abstract": (paper.abstract or "")[:MAX_ABSTRACT],
        "categories": paper.categories,
        "venue": paper.venue,
    }


def _store(session: Session, paper: DiscoveryPaper, entry: dict[str, Any], tag: str) -> None:
    paper.triage = {key: entry[key] for key in (*GRADES, "note", "is_survey")}
    paper.triage_version = tag
    # A source may already know it is one (OpenAlex's work type): the model only adds.
    paper.is_survey = paper.is_survey or entry["is_survey"]
    session.add(paper)

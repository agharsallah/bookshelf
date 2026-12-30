"""The `explain_words` job (docs/GLOSSARY.md): read what is new, explain its hard words.

    papers whose texts were not read yet → batches → explain-words
      → explanations a check finds too hard go back, twice at most
      → words the glossary lacks are added, each once → which paper uses which word

Each batch is committed, so a retry goes on with the papers that are left. A usage limit fails
the job; a batch without a usable reply stays unread and the next job tries it again.
"""

import logging
from collections.abc import Sequence
from typing import Any

from sqlmodel import Session

from app.discovery.application.skillrun import (
    Metered,
    discovery_skill,
    raise_if_limit,
    run_skill,
    version_tag,
)
from app.distillation.application.job_requests import enqueue_or_live
from app.distillation.application.model_runner import ModelRunner, OutputError, RunnerError
from app.distillation.domain.skill import Skill
from app.glossary.application.texts import all_texts, explanations
from app.glossary.domain import checks
from app.glossary.domain.names import key
from app.glossary.domain.paper_texts import PaperTexts
from app.glossary.infrastructure import store
from app.jobs.queue import JobSpec
from app.jobs.vocabulary import JobKind
from app.models import Job

Word = dict[str, Any]

logger = logging.getLogger(__name__)

SKILL_NAME = "explain-words"
BATCH = 4  # papers in one call
ROUNDS = 2  # times an explanation that is not easy goes back


def ask(session: Session) -> Job:
    """Queue the job, or return the one already waiting. Commits."""
    job, _ = enqueue_or_live(session, JobSpec(kind=JobKind.EXPLAIN_WORDS, skill=SKILL_NAME))
    return job


def run_explain_words(
    session: Session, *, runner: ModelRunner
) -> tuple[dict[str, Any], int | None]:
    """Read every paper that waits; returns the job's result and the tokens spent."""
    skill, meter = discovery_skill(SKILL_NAME), Metered(runner)
    papers = all_texts(session)
    waiting = store.unread(session, papers)
    result: dict[str, Any] = {"papers": 0, "words": 0, "hard": 0, "unread": 0}
    refused: RunnerError | OutputError | None = None
    for at in range(0, len(waiting), BATCH):
        batch = waiting[at : at + BATCH]
        try:
            words, hard = _explain(session, skill, batch, runner=meter)
        except (OutputError, RunnerError) as exc:
            if isinstance(exc, RunnerError):
                raise_if_limit(exc)
            refused = exc
            result["unread"] += len(batch)
            logger.warning("Papers stay unread for the glossary", extra={"error": str(exc)})
            continue
        result["words"] += store.add(session, words, version=version_tag(skill))
        result["hard"] += hard
        result["papers"] += len(batch)
        store.mark_read(session, batch, version=version_tag(skill))
        session.commit()
    if refused is not None and not result["papers"]:
        raise refused  # not one bad batch: nothing came back at all
    store.link_uses(session, papers)
    session.commit()
    return result, meter.tokens


def _explain(
    session: Session, skill: Skill, batch: Sequence[PaperTexts], *, runner: ModelRunner
) -> tuple[list[Word], int]:
    """The batch's new words, and how many of their explanations are still not easy."""
    texts = "\n\n".join(p.body for p in batch)
    rows = store.terms(session)
    glossary = {key(name) for row in rows for name in row.names}
    known = explanations(session, batch)
    inputs = {
        "papers": [{"title": p.title, "texts": list(p.texts)} for p in batch],
        "known": [
            {"term": name, "meaning": meaning}
            for name, meaning in known.items()
            if key(name) not in glossary
        ],
        "explained": [row.term for row in store.finder(rows).find(texts)],
    }
    hard_names = [name for row in rows for name in row.names]
    output = run_skill(session, skill, inputs, runner=runner)
    words = [w for w in output["words"] if checks.usable(w, texts)]
    check = checks.EasyCheck([*hard_names, *(name for w in words for name in checks.names_of(w))])

    def problem_of(word: Word) -> str | None:
        # An explanation the glossary has stays: this one will not be used.
        return None if key(word["term"]) in glossary else check.problem(word)

    for _ in range(ROUNDS):
        again = [{**w, "problem": problem} for w in words if (problem := problem_of(w))]
        if not again:
            break
        easier = _easier(session, skill, again, runner=runner)
        words = [w | easier.get(key(w["term"]), {}) for w in words]
    return words, sum(problem_of(w) is not None for w in words)


def _easier(
    session: Session, skill: Skill, again: list[Word], *, runner: ModelRunner
) -> dict[str, Word]:
    """Word key → its explanation, said again. Nothing usable: the words stay as they were."""
    empty: dict[str, list[Any]] = {"papers": [], "known": [], "explained": []}
    try:
        output = run_skill(session, skill, {**empty, "again": again}, runner=runner)
    except (OutputError, RunnerError) as exc:
        if isinstance(exc, RunnerError):
            raise_if_limit(exc)
        logger.warning("Explanations stay as hard as they were", extra={"error": str(exc)})
        return {}
    return {key(w["term"]): {k: w[k] for k in ("meaning", "example")} for w in output["words"]}

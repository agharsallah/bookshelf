"""The write stage (docs/DISCOVERY.md §2): an overview per pick, then the digest.

    pick without an overview from the current skill version
      → full text (else the abstract) → overview-paper → quotes checked → stored, committed
    pick without connections → relate-paper → what it changes for you (`connections`)
    all picks, your goals and gaps → write-digest → run.digest
    the news feeds → write-news → run.digest.news (`news`) → done

One paper whose reply stays unusable, or that the model refuses, goes without an overview; a
digest whose reply does leaves `run.digest` null. A usage limit, or a model that answers for no
paper at all, fails the job, and its retry goes on with the papers that are left.
"""

import logging
import re
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from sqlmodel import Session, col, select

from app.db.session import release
from app.discovery.application import connections, news, reports, runs
from app.discovery.application.activity import Activity
from app.discovery.application.gaps import open_gaps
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
from app.discovery.domain.quotes import QuoteChecker
from app.discovery.domain.vocabulary import DiscoveryStage
from app.discovery.infrastructure.fulltext import FullTextReader
from app.distillation.application.model_runner import ModelRunner, OutputError, RunnerError
from app.distillation.domain.skill import Skill
from app.models import DiscoveryPaper, DiscoveryPick, DiscoveryRun
from app.retrieval.infrastructure.embedding import Embedder

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger(__name__)

OVERVIEW_SKILL = "overview-paper"
DIGEST_SKILL = "write-digest"
PARTS = ("problem", "idea", "key_result", "limits", "for_whom")
LEARNING = ("takeaway", "terms", "check")  # what helps you keep it; since overview-paper@2
MAX_AUTHORS = 20

Picked = tuple[DiscoveryPick, DiscoveryPaper]


def run_write(
    session: Session,
    run: DiscoveryRun,
    *,
    client: "httpx.Client",
    embedder: Embedder,
    overview_runner: ModelRunner,
    connect_runner: ModelRunner,
    digest_runner: ModelRunner,
    news_runner: ModelRunner,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Any], int | None]:
    """Write what is missing and finish the run; returns the job's result and its tokens."""
    picked = _picked(session, run)
    overviews, relating = Metered(overview_runner), Metered(connect_runner)
    digests, telling = Metered(digest_runner), Metered(news_runner)
    interests = Interests.model_validate(run.interests)
    skill = discovery_skill(OVERVIEW_SKILL)
    reader = FullTextReader(client, sleep=sleep)
    result: dict[str, Any] = {"picks": len(picked), "overviews": 0, "without_overview": 0}
    refused: RunnerError | None = None

    def written_now(paper: DiscoveryPaper) -> bool:
        return paper.overview is not None and paper.overview_version == version_tag(skill)

    activity = Activity(run, DiscoveryStage.WRITE)
    activity.reading([(p.title, "done" if written_now(p) else "waiting") for _, p in picked])
    release(session)
    activity.step("reading", total=len(picked))
    for at, (_, paper) in enumerate(picked):
        if written_now(paper):
            continue
        activity.read(at, "reading")
        activity.advance(at, detail=paper.title)
        try:
            written = write_overview(session, paper, skill, reader=reader, runner=overviews)
        except RunnerError as exc:
            raise_if_limit(exc)
            refused, written = exc, False
            logger.warning(
                "The model refused a pick", extra={"paper": str(paper.id), "error": str(exc)}
            )
        result["overviews" if written else "without_overview"] += 1
        activity.read(at, "done" if written else "failed")
    if refused is not None and not any(paper.overview for _, paper in picked):
        raise refused  # not one bad paper: the model cannot be reached

    _connect(session, run, picked, interests, activity, embedder=embedder, runner=relating)
    if picked:
        activity.step("digest")
    digest = write_digest(session, picked, interests, runner=digests) if picked else None
    if digest is not None:
        activity.step("news")
        digest["news"] = news.write_news(
            session, run.id, run.run_date, interests, client=client, runner=telling
        )
    if not runs.hold(session, run, DiscoveryStage.WRITE):
        return dict(runs.PAST), None
    run.digest = digest
    if picked and digest is None:
        result["note"] = "the digest text could not be written; the papers are shown without it"
    runs.advance(session, run, DiscoveryStage.DONE)
    spent = [m.tokens for m in (overviews, relating, digests, telling) if m.tokens is not None]
    return result, sum(spent) if spent else None


def _connect(
    session: Session,
    run: DiscoveryRun,
    picked: Sequence[Picked],
    interests: Interests,
    activity: Activity,
    *,
    embedder: Embedder,
    runner: ModelRunner,
) -> None:
    """Relate each pick to what you know. The digest is worth having without it, so apart from a
    usage limit nothing here fails the run."""
    waiting = [p for _, p in picked if p.overview and p.connections is None]
    if not waiting:
        return
    activity.step("connecting", total=len(waiting))
    for at, paper in enumerate(waiting):
        activity.advance(at, detail=paper.title)
        try:
            connections.connect(
                session, paper, interests, embedder=embedder, runner=runner, run_id=run.id
            )
        except RunnerError as exc:
            raise_if_limit(exc)
            logger.warning(
                "A pick stays without connections",
                extra={"paper": str(paper.id), "error": str(exc)},
            )
        except Exception:
            session.rollback()
            logger.exception("Connections failed", extra={"paper": str(paper.id)})


def _picked(session: Session, run: DiscoveryRun) -> Sequence[Picked]:
    return session.exec(
        select(DiscoveryPick, DiscoveryPaper)
        .join(DiscoveryPaper, col(DiscoveryPaper.id) == col(DiscoveryPick.paper_id))
        .where(DiscoveryPick.run_id == run.id)
        .order_by(col(DiscoveryPick.position))
    ).all()


# --- One paper ---------------------------------------------------------------------------


def write_overview(
    session: Session,
    paper: DiscoveryPaper,
    skill: Skill,
    *,
    reader: FullTextReader,
    runner: ModelRunner,
) -> bool:
    """Store the paper's overview and commit it; False when there is none to store."""
    release(session)  # no transaction open through the download
    text = reader.read(arxiv_id=paper.arxiv_id, pdf_url=paper.pdf_url)
    if text is None and not paper.abstract:
        logger.warning("Nothing to read for an overview", extra={"paper": str(paper.id)})
        return False
    quotes = QuoteChecker(f"{paper.abstract or ''}\n\n{text or ''}")
    inputs = {
        "title": paper.title,
        "authors": paper.authors[:MAX_AUTHORS],
        "abstract": paper.abstract,
        "full_text": text,
        **reports.correction(session, paper.id, reports.OVERVIEW),
    }
    try:
        output = run_skill(session, skill, inputs, runner=runner, should=quotes.problems)
    except OutputError as exc:
        logger.warning(
            "A pick stays without an overview", extra={"paper": str(paper.id), "error": str(exc)}
        )
        return False
    paper.overview = {
        **{part: output[part] for part in (*PARTS, *LEARNING)},
        "quotes": quotes.keep(output["quotes"]),
        "basis": "full_text" if text is not None else "abstract",
    }
    paper.overview_version = version_tag(skill)
    session.add(paper)
    reports.resolve(session, paper.id, reports.OVERVIEW)
    release(session)  # commits, so a retry does not pay for this paper again
    return True


# --- The digest --------------------------------------------------------------------------


def write_digest(
    session: Session, picked: Sequence[Picked], interests: Interests, *, runner: ModelRunner
) -> dict[str, Any] | None:
    """The digest body with stored paper ids, or None when no reply was usable."""
    by_id = dict(zip(short_ids(len(picked)), picked, strict=True))

    def every_pick_once(output: dict[str, Any]) -> list[str]:
        given = [i for theme in output["themes"] for i in theme["paper_ids"]]
        return [f"themes: {p}" for p in id_problems(given, list(by_id))]

    def no_ids_in_text(output: dict[str, Any]) -> list[str]:
        shown = sorted({i for text in _texts(output) for i in _ID.findall(text) if i in by_id})
        return [f"{i} is in the text: name the paper instead" for i in shown]

    try:
        output = run_skill(
            session,
            discovery_skill(DIGEST_SKILL),
            {
                "picks": [_shown(i, pick, paper) for i, (pick, paper) in by_id.items()],
                "goals": [g.model_dump() for g in interests.goals],
                "gaps": [{"concept": g.concept, "text": g.text} for g in open_gaps(session)],
            },
            runner=runner,
            must=every_pick_once,
            should=no_ids_in_text,
        )
    except OutputError as exc:
        logger.warning("The run gets no digest text", extra={"error": str(exc)})
        return None
    except RunnerError as exc:
        raise_if_limit(exc)
        logger.warning("The model refused the digest text", extra={"error": str(exc)})
        return None

    def named(text: str) -> str:
        """An id the model left in the text anyway becomes the paper's title."""
        return _ID.sub(lambda m: by_id[m[0]][1].title if m[0] in by_id else m[0], text)

    primer = output["primer"]
    return {
        "headline": named(output["headline"]),
        "intro": named(output["intro"]),
        "primer": {k: named(primer[k]) for k in ("concept", "text")} if primer else None,
        "themes": [
            {
                "title": named(theme["title"]),
                "text": named(theme["text"]),
                "paper_ids": [str(by_id[i][1].id) for i in theme["paper_ids"]],
            }
            for theme in output["themes"]
        ],
    }


_ID = re.compile(r"\bP\d+\b")


def _texts(output: dict[str, Any]) -> list[str]:
    themes, primer = output["themes"], output["primer"] or {}
    return [
        output["headline"],
        output["intro"],
        *primer.values(),
        *(t[k] for t in themes for k in ("title", "text")),
    ]


def _shown(short_id: str, pick: DiscoveryPick, paper: DiscoveryPaper) -> dict[str, Any]:
    overview = paper.overview
    return {
        "id": short_id,
        "title": paper.title,
        "track": pick.track.value,
        "wildcard": pick.wildcard,
        "why": pick.why,
        "overview": {part: overview.get(part) for part in PARTS} if overview else None,
        "abstract": None if overview else paper.abstract,
        "connections": connections.shown(paper),
    }

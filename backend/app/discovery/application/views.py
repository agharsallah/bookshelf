"""Read models: stored papers and runs as the API shows them, loaded in batches."""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from sqlmodel import Session, col, select

from app.discovery.application.reports import open_reports
from app.discovery.application.runs import local_today, run_state
from app.discovery.domain.interests import Interests
from app.discovery.domain.scoring import citations_per_month
from app.discovery.domain.vocabulary import DiscoveryFeedbackKind, ExplanationKind
from app.jobs.vocabulary import JobKind, JobState
from app.library.domain.vocabulary import Genre
from app.models import (
    DiscoveryCard,
    DiscoveryExplanation,
    DiscoveryFeedback,
    DiscoveryPaper,
    DiscoveryPick,
    DiscoveryRun,
    DiscoverySignal,
    Document,
    Job,
    PaperMeta,
    ReadingCandidate,
)
from app.papers.domain.works import title_key
from app.schemas.discovery import (
    DigestBody,
    DiscoveryPaperPublic,
    ExplanationRef,
    PaperConnections,
    PaperGrades,
    PaperOverview,
    PaperShelfState,
    PaperSignals,
    PickPublic,
    ReportRef,
    RunActivity,
    RunCounts,
    RunDetail,
    RunProgress,
    RunSummary,
    ShortlistItem,
)

_SIGNALS = ("upvotes", "stars", "citations", "citation_percentile")


def page_url(paper: DiscoveryPaper) -> str | None:
    if paper.arxiv_id:
        return f"https://arxiv.org/abs/{paper.arxiv_id}"
    if paper.doi:
        return f"https://doi.org/{paper.doi}"
    return f"https://openalex.org/{paper.openalex_id}" if paper.openalex_id else None


class ShelfStates:
    """Where each paper stands with the shelf: by its candidate, else by identity."""

    def __init__(self, session: Session, papers: Sequence[DiscoveryPaper]) -> None:
        ids = [p.candidate_id for p in papers if p.candidate_id]
        self._candidates = {
            c.id: c
            for c in session.exec(select(ReadingCandidate).where(col(ReadingCandidate.id).in_(ids)))
        }
        self._jobs: dict[str, Job] = {}
        jobs = select(Job).where(
            Job.kind == JobKind.PAPER_FETCH, col(Job.input_hash).in_([str(i) for i in ids])
        )
        for job in session.exec(jobs.order_by(col(Job.created_at))):
            self._jobs[str(job.input_hash)] = job  # the newest wins
        self._slugs: dict[uuid.UUID, str] = {}
        self._by_key: dict[str, str] = {}
        shelf = (
            select(Document, PaperMeta)
            .join(PaperMeta, col(PaperMeta.document_id) == col(Document.id), isouter=True)
            .where(Document.genre == Genre.PAPER)
        )
        for document, meta in session.exec(shelf) if papers else ():
            self._slugs[document.id] = document.slug
            self._by_key[f"title:{title_key(document.title)}"] = document.slug
            for name in ("arxiv_id", "doi", "openalex_id") if meta else ():
                if value := getattr(meta, name):
                    self._by_key[f"{name}:{value.lower()}"] = document.slug

    def of(self, paper: DiscoveryPaper) -> PaperShelfState:
        candidate = self._candidates.get(paper.candidate_id) if paper.candidate_id else None
        if candidate and candidate.document_id in self._slugs:
            slug = self._slugs[candidate.document_id]
            return PaperShelfState(state="on_shelf", document_slug=slug)
        keys = [
            f"{name}:{value.lower()}"
            for name in ("arxiv_id", "doi", "openalex_id")
            if (value := getattr(paper, name))
        ]
        for key in (*keys, f"title:{paper.title_key}"):
            if key in self._by_key:
                return PaperShelfState(state="on_shelf", document_slug=self._by_key[key])
        job = self._jobs.get(str(paper.candidate_id)) if candidate else None
        if job is None or job.state is JobState.DONE:
            return PaperShelfState(state="none")
        lost = job.state in (JobState.FAILED, JobState.SKIPPED)
        return PaperShelfState(state="failed" if lost else "adding", job_id=job.id)


def latest_signals(
    session: Session, paper_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, dict[str, float | int]]:
    """Per paper, the newest number known for each signal, whatever source gave it."""
    rows = session.exec(
        select(DiscoverySignal)
        .where(col(DiscoverySignal.paper_id).in_(list(paper_ids)))
        .order_by(col(DiscoverySignal.observed_on), col(DiscoverySignal.source))
    )
    latest: dict[uuid.UUID, dict[str, float | int]] = defaultdict(dict)
    for row in rows:
        latest[row.paper_id] |= {n: v for n in _SIGNALS if (v := getattr(row, n)) is not None}
    return latest


def papers_public(
    session: Session, papers: Sequence[DiscoveryPaper], *, today: date | None = None
) -> dict[uuid.UUID, DiscoveryPaperPublic]:
    today = today or local_today()
    ids = [p.id for p in papers]
    signals = latest_signals(session, ids)
    shelf = ShelfStates(session, papers)
    feedback: dict[uuid.UUID, list[DiscoveryFeedbackKind]] = defaultdict(list)
    for given in session.exec(
        select(DiscoveryFeedback)
        .where(col(DiscoveryFeedback.paper_id).in_(ids))
        .order_by(col(DiscoveryFeedback.created_at))
    ):
        feedback[given.paper_id].append(given.kind)
    delivered = {
        paper_id: (run_id, run_date)
        for paper_id, run_id, run_date in session.exec(
            select(col(DiscoveryPick.paper_id), col(DiscoveryRun.id), col(DiscoveryRun.run_date))
            .join(DiscoveryRun, col(DiscoveryRun.id) == col(DiscoveryPick.run_id))
            .where(col(DiscoveryPick.paper_id).in_(ids))
        )
    }
    explained: dict[uuid.UUID, list[ExplanationRef]] = defaultdict(list)
    made = DiscoveryExplanation
    for paper_id, made_id, kind, question in session.exec(
        select(made.paper_id, made.id, made.kind, made.question)
        .where(col(made.paper_id).in_(ids))
        .order_by(col(made.created_at))
    ):
        ref = ExplanationRef(id=made_id, kind=ExplanationKind(kind), question=question or None)
        explained[paper_id].append(ref)
    reported = open_reports(session, ids)
    remembered: dict[uuid.UUID, list[str]] = defaultdict(list)
    for paper_id, key in session.exec(
        select(DiscoveryCard.paper_id, DiscoveryCard.source_key)
        .where(col(DiscoveryCard.paper_id).in_(ids))
        .order_by(col(DiscoveryCard.created_at))
    ):
        remembered[paper_id].append(key)
    out: dict[uuid.UUID, DiscoveryPaperPublic] = {}
    for paper in papers:
        run_id, run_date = delivered.get(paper.id, (None, None))
        known = signals.get(paper.id, {})
        rate = citations_per_month(paper_citations(known), paper.published_on, today)
        out[paper.id] = DiscoveryPaperPublic(
            **paper.model_dump(include=_PLAIN),
            url=page_url(paper),
            signals=PaperSignals.model_validate({**known, "citations_per_month": rate}),
            grades=PaperGrades.model_validate(paper.triage) if paper.triage else None,
            overview=PaperOverview.model_validate(paper.overview) if paper.overview else None,
            connections=PaperConnections.model_validate(paper.connections)
            if paper.connections
            else None,
            reports=[
                ReportRef(source_key=r.source_key, problem=r.problem, note=r.note)
                for r in reported.get(paper.id, [])
            ],
            feedback=feedback.get(paper.id, []),
            shelf=shelf.of(paper),
            explanations=explained.get(paper.id, []),
            remembered=remembered.get(paper.id, []),
            delivered_on=run_date,
            delivered_run_id=run_id,
        )
    return out


_PLAIN = {
    "id", "title", "authors", "abstract", "categories", "topics", "sources", "published_on",
    "venue", "peer_reviewed", "is_survey", "arxiv_id", "doi", "pdf_url", "code_url",
    "project_url",
}  # fmt: skip


def paper_citations(signals: Mapping[str, float | int]) -> int | None:
    value = signals.get("citations")
    return int(value) if value is not None else None


def paper_public(session: Session, paper: DiscoveryPaper) -> DiscoveryPaperPublic:
    return papers_public(session, [paper])[paper.id]


def summaries(session: Session, runs: Sequence[DiscoveryRun]) -> list[RunSummary]:
    jobs = {
        j.id: j
        for j in session.exec(
            select(Job).where(col(Job.id).in_([r.job_id for r in runs if r.job_id]))
        )
    }
    titles: dict[uuid.UUID, list[str]] = defaultdict(list)
    for run_id, title in session.exec(
        select(col(DiscoveryPick.run_id), col(DiscoveryPaper.title))
        .join(DiscoveryPaper, col(DiscoveryPaper.id) == col(DiscoveryPick.paper_id))
        .where(col(DiscoveryPick.run_id).in_([r.id for r in runs]))
        .order_by(col(DiscoveryPick.position))
    ):
        titles[run_id].append(title)
    return [
        _summary(run, jobs.get(run.job_id) if run.job_id else None, titles[run.id]) for run in runs
    ]


def _summary(run: DiscoveryRun, job: Job | None, titles: list[str]) -> RunSummary:
    state = run_state(run, job)
    error = (job.error if job else None) or "Its job no longer exists; start it again."
    return RunSummary(
        **run.model_dump(include={
            "id", "run_date", "sequence", "trigger", "job_id", "created_at", "finished_at",
        }),
        stage=run.stage.value,
        state=state,
        error=error if state == "failed" else None,
        headline=(run.digest or {}).get("headline"),
        paper_titles=titles,
        counts=RunCounts.model_validate(run.counts),
    )  # fmt: skip


def progress(session: Session, run: DiscoveryRun) -> RunProgress:
    return RunProgress(**summaries(session, [run])[0].model_dump(), activity=_activity(run))


def _activity(run: DiscoveryRun) -> RunActivity | None:
    stored = (run.counts or {}).get("activity")
    return RunActivity.model_validate(stored) if stored else None


def detail(session: Session, run: DiscoveryRun) -> RunDetail:
    rows = session.exec(
        select(DiscoveryPick, DiscoveryPaper)
        .join(DiscoveryPaper, col(DiscoveryPaper.id) == col(DiscoveryPick.paper_id))
        .where(DiscoveryPick.run_id == run.id)
        .order_by(col(DiscoveryPick.position))
    ).all()
    papers = papers_public(session, [paper for _, paper in rows])
    listed = [uuid.UUID(str(item["paper_id"])) for item in run.shortlist]
    urls = {
        p.id: page_url(p)
        for p in session.exec(select(DiscoveryPaper).where(col(DiscoveryPaper.id).in_(listed)))
    }
    return RunDetail(
        **progress(session, run).model_dump(),
        digest=DigestBody.model_validate(run.digest) if run.digest else None,
        picks=[
            PickPublic(
                **pick.model_dump(
                    include={"position", "track", "wildcard", "score", "score_parts", "why"}
                ),
                paper=papers[paper.id],
            )
            for pick, paper in rows
        ],
        shortlist=[
            ShortlistItem.model_validate({**item, "url": urls.get(paper_id)})
            for item, paper_id in zip(run.shortlist, listed, strict=True)
        ],
        source_errors=run.source_errors,
        interests=Interests.model_validate(run.interests),
    )

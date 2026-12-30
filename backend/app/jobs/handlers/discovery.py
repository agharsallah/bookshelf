"""Discover jobs (docs/DISCOVERY.md §2, §11): the three stages of a run, interest tuning, and the
explanations you ask for.

    discovery_collect  payload.run_id → app.discovery.application.collect
    discovery_rank     payload.run_id → app.discovery.application.rank
    discovery_write    payload.run_id → app.discovery.application.write
    tune_interests     (global)       → app.discovery.application.tune
    explain_pick       payload.{paper_id, kind, question} → app.discovery.application.explanations
    refresh_pick       payload.{paper_id, part} → app.discovery.application.refresh
    grade_answer       payload.answer_id → app.discovery.application.quiz
    refresh_news       payload.run_id → app.discovery.application.news

A stage commits its work together with the move to the next stage, so a retry repeats only
what was not stored. HTTP goes through `app.papers.infrastructure.http.http_client()`.
"""

import uuid

from app.discovery.application import (
    collect,
    explanations,
    news,
    quiz,
    rank,
    refresh,
    tune,
    write,
)
from app.discovery.application.runs import PAST, run_for_job
from app.discovery.infrastructure.fulltext import FullTextReader
from app.glossary.application import explain as glossary
from app.jobs.handlers.skills import default_runner
from app.jobs.registry import HandlerResult, JobContext, PermanentJobError, handler
from app.jobs.vocabulary import JobKind
from app.papers.infrastructure.http import http_client
from app.retrieval.infrastructure.embedding import get_embedder
from app.telemetry.recorder import recorded


@handler(JobKind.DISCOVERY_COLLECT)
def run_discovery_collect(ctx: JobContext) -> HandlerResult:
    if (run := run_for_job(ctx.session, ctx.job)) is None:
        return HandlerResult(result=PAST)
    with http_client() as client:
        return HandlerResult(result=collect.run_collect(ctx.session, run, client))


@handler(JobKind.DISCOVERY_RANK)
def run_discovery_rank(ctx: JobContext) -> HandlerResult:
    if (run := run_for_job(ctx.session, ctx.job)) is None:
        return HandlerResult(result=PAST)
    runner = recorded(default_runner(), ctx.job, skill="triage-papers")
    result, tokens = rank.run_rank(ctx.session, run, embedder=get_embedder(), runner=runner)
    return HandlerResult(result=result, cost_tokens=tokens)


@handler(JobKind.DISCOVERY_WRITE)
def run_discovery_write(ctx: JobContext) -> HandlerResult:
    if (run := run_for_job(ctx.session, ctx.job)) is None:
        return HandlerResult(result=PAST)
    with http_client() as client:
        result, tokens = write.run_write(
            ctx.session,
            run,
            client=client,
            embedder=get_embedder(),
            overview_runner=recorded(default_runner(), ctx.job, skill="overview-paper"),
            connect_runner=recorded(default_runner(), ctx.job, skill="relate-paper"),
            digest_runner=recorded(default_runner(), ctx.job, skill="write-digest"),
            news_runner=recorded(default_runner(), ctx.job, skill="write-news"),
        )
    glossary.ask(ctx.session)  # the new papers' hard words, once the digest can be read
    return HandlerResult(result=result, cost_tokens=tokens)


@handler(JobKind.TUNE_INTERESTS)
def run_tune_interests(ctx: JobContext) -> HandlerResult:
    runner = recorded(default_runner(), ctx.job, skill="tune-interests")
    result, tokens = tune.run_tune(ctx.session, runner=runner)
    return HandlerResult(result=result, cost_tokens=tokens)


@handler(JobKind.EXPLAIN_PICK)
def run_explain_pick(ctx: JobContext) -> HandlerResult:
    paper, kind, question = explanations.request_of(ctx.session, ctx.job)
    runner = recorded(default_runner(), ctx.job, skill=explanations.SKILLS[kind])
    with http_client() as client:
        result, tokens = explanations.run_explain(
            ctx.session, paper, kind, question, reader=FullTextReader(client), runner=runner
        )
    return HandlerResult(result=result, cost_tokens=tokens)


@handler(JobKind.REFRESH_PICK)
def run_refresh_pick(ctx: JobContext) -> HandlerResult:
    paper, part = refresh.request_of(ctx.session, ctx.job)
    skill = "overview-paper" if part == "overview" else "relate-paper"
    runner = recorded(default_runner(), ctx.job, skill=skill)
    with http_client() as client:
        result, tokens = refresh.run_refresh(
            ctx.session,
            paper,
            part,
            reader=FullTextReader(client),
            embedder=get_embedder(),
            runner=runner,
        )
    return HandlerResult(result=result, cost_tokens=tokens)


@handler(JobKind.GRADE_ANSWER)
def run_grade_answer(ctx: JobContext) -> HandlerResult:
    try:
        answer_id = uuid.UUID(str((ctx.job.payload or {}).get("answer_id")))
    except ValueError as exc:
        raise PermanentJobError("grade_answer needs the answer's id.") from exc
    runner = recorded(default_runner(), ctx.job, skill=quiz.SKILL_NAME)
    result, tokens = quiz.run_grade(ctx.session, answer_id, runner=runner)
    return HandlerResult(result=result, cost_tokens=tokens)


@handler(JobKind.REFRESH_NEWS)
def run_refresh_news(ctx: JobContext) -> HandlerResult:
    run = news.request_of(ctx.session, ctx.job)
    runner = recorded(default_runner(), ctx.job, skill=news.SKILL)
    with http_client() as client:
        result, tokens = news.run_refresh(ctx.session, run, client=client, runner=runner)
    return HandlerResult(result=result, cost_tokens=tokens)

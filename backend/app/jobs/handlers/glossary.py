"""`explain_words` (docs/GLOSSARY.md): explain the hard words of papers not read yet."""

from app.glossary.application.explain import SKILL_NAME, run_explain_words
from app.jobs.handlers.skills import default_runner
from app.jobs.registry import HandlerResult, JobContext, handler
from app.jobs.vocabulary import JobKind
from app.telemetry.recorder import recorded


@handler(JobKind.EXPLAIN_WORDS)
def run_explain_words_job(ctx: JobContext) -> HandlerResult:
    runner = recorded(default_runner(), ctx.job, skill=SKILL_NAME)
    result, tokens = run_explain_words(ctx.session, runner=runner)
    return HandlerResult(result=result, cost_tokens=tokens)

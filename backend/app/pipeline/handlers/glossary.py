"""`explain_words` (docs/GLOSSARY.md): explain the hard words of papers not read yet."""

from app.glossary.explain import SKILL_NAME, run_explain_words
from app.jobs.registry import HandlerResult, JobContext, handler
from app.models.enums import JobKind
from app.pipeline.handlers.skills import default_runner
from app.telemetry.recorder import recorded


@handler(JobKind.EXPLAIN_WORDS)
def run_explain_words_job(ctx: JobContext) -> HandlerResult:
    runner = recorded(default_runner(), ctx.job, skill=SKILL_NAME)
    result, tokens = run_explain_words(ctx.session, runner=runner)
    return HandlerResult(result=result, cost_tokens=tokens)

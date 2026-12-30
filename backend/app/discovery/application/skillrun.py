"""Run a Discover utility skill (docs/DISCOVERY.md §6) through the CLI runner.

A skill's checks come in two strengths. `must` problems make a reply unusable. `should`
problems are sent back on the one retry, but a reply that still has them is returned, and
the caller mends it (drops an unfound quote, say) instead of losing the paper.
"""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.core.config import get_settings
from app.db.session import release
from app.distillation.application.model_runner import (
    ModelRunner,
    OutputError,
    RunnerError,
    RunResult,
    UsageLimitError,
    run_structured,
)
from app.distillation.domain.gates import schema_errors
from app.distillation.domain.skill import Skill, render_prompt
from app.distillation.domain.vocabulary import Tier
from app.distillation.infrastructure.skills import load_skill

Check = Callable[[dict[str, Any]], list[str]]


def discovery_skill(name: str) -> Skill:
    return load_skill(get_settings().skills_dir / name)


def version_tag(skill: Skill) -> str:
    """What the `_version` columns hold: `<skill>@<version>`."""
    return f"{skill.name}@{skill.version}"


def short_ids(count: int) -> list[str]:
    """`P1`, `P2`, …: the ids a prompt uses, since models miscopy uuids."""
    return [f"P{n}" for n in range(1, count + 1)]


def id_problems(given: list[str], wanted: Sequence[str]) -> list[str]:
    """Each wanted id exactly once, and no other."""
    problems = []
    if missing := [i for i in wanted if i not in given]:
        problems.append(f"missing: {', '.join(missing)}")
    if repeated := sorted({i for i in given if given.count(i) > 1}):
        problems.append(f"given more than once: {', '.join(repeated)}")
    if unknown := sorted(set(given) - set(wanted)):
        problems.append(f"not in the input: {', '.join(unknown)}")
    return problems


def raise_if_limit(exc: RunnerError) -> None:
    """Nothing more can run until a usage limit resets: that failure is the job's."""
    if isinstance(exc, UsageLimitError):
        raise exc


class Metered:
    """A runner that adds up its tokens, so replies that were refused are counted too."""

    def __init__(self, runner: ModelRunner) -> None:
        self._runner = runner
        self.tokens: int | None = None

    def run(self, prompt: str, *, tier: Tier, images: Sequence[Path] = ()) -> RunResult:
        result = self._runner.run(prompt, tier=tier, images=images)
        if result.cost_tokens is not None:
            self.tokens = (self.tokens or 0) + result.cost_tokens
        return result


def run_skill(
    session: Session,
    skill: Skill,
    inputs: dict[str, Any],
    *,
    runner: ModelRunner,
    must: Check | None = None,
    should: Check | None = None,
) -> dict[str, Any]:
    """The skill's output for `inputs`. Commits first: no transaction stays open meanwhile.

    Raises `OutputError` when no reply was usable; a `RunnerError` passes through."""
    usable: tuple[int, dict[str, Any]] | None = None

    def problems(output: dict[str, Any]) -> list[str]:
        nonlocal usable
        found = schema_errors(skill.schema, output) or (must(output) if must else [])
        if found:
            return found
        wanted = should(output) if should else []
        if usable is None or len(wanted) <= usable[0]:
            usable = (len(wanted), output)
        return wanted

    prompt = render_prompt(skill.prompt, inputs)
    release(session)
    try:
        return run_structured(runner, prompt, tier=skill.meta.tier, validate=problems).output
    except OutputError:
        if usable is None:
            raise
        return usable[1]

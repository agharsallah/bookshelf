"""The port every model call goes through, whatever runs the model behind it (D18).

`ModelRunner` is implemented by the CLIs in `app.distillation.infrastructure` and, in tests, by
`FakeRunner`. `run_structured` turns a reply into a validated JSON object, retrying once with the
errors appended (§14 Schema gate).
"""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from app.distillation.domain.vocabulary import Tier
from app.telemetry import run_log

_FENCE = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*\n(.*?)\n\s*```\s*$", re.DOTALL)


class RunnerError(RuntimeError):
    """The CLI failed (exit code, timeout, error envelope). Transient: the queue retries.

    `reached_model` is False when the envelope shows the model was never called (no API
    time): the call did no work, so the run ceiling gives its run back
    (`app.distillation.application.ceiling`).
    `external_run_id` is set once a Cursor session exists, including when it fails, so the
    call can still be resumed in Cursor (`agent --resume <id>`).
    """

    def __init__(
        self,
        message: str,
        *,
        reached_model: bool = True,
        external_run_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.reached_model = reached_model
        self.external_run_id = external_run_id


class UsageLimitError(RunnerError):
    """The account hit a usage or rate limit. Nothing more can run until it resets."""


class OutputError(ValueError):
    """The reply is not a valid output object, even after the one retry."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True, slots=True)
class RunResult:
    text: str
    model: str | None
    cost_tokens: int | None
    duration_ms: int
    usage: dict[str, Any] = field(default_factory=dict)  # the envelope's raw token counts
    cost_usd: float | None = None  # `total_cost_usd`: what the CLI says the call cost
    api_ms: int | None = None  # `duration_api_ms`: time inside model API calls
    turns: int | None = None  # `num_turns`: model turns (tool use makes more than one)
    external_run_id: str | None = None  # Cursor session id, for `agent --resume`


class ModelRunner(Protocol):
    def run(self, prompt: str, *, tier: Tier, images: Sequence[Path] = ()) -> RunResult: ...


def _no_constant(name: str) -> Any:
    """`NaN` / `Infinity` parse in Python but are not JSON, and Postgres JSONB refuses them:
    reject them here, where the retry can still fix the reply for free."""
    raise OutputError([f"reply is not valid JSON: {name} is not a number JSON allows"])


_EXCERPT = 60


def _json_problem(exc: json.JSONDecodeError) -> str:
    """A parse error the retry can act on. The retry prompt does not carry the rejected
    reply, so "at char 1384" alone points nowhere: quote the text just before the failure,
    where the usual culprit sits — a `"` copied from the source and left unescaped."""
    before = exc.doc[max(0, exc.pos - _EXCERPT) : exc.pos]
    return (
        f"reply is not valid JSON: {exc.msg} at char {exc.pos}, just after {before!r}; "
        'a double quote inside a string must be written \\"'
    )


def extract_json(text: str) -> dict[str, Any]:
    """Parse a reply into one JSON object: strip ``` fences, else take the outermost `{…}`."""
    fenced = _FENCE.match(text)
    candidate = fenced.group(1) if fenced else text
    start, end = candidate.find("{"), candidate.rfind("}")
    if start == -1 or end < start:
        raise OutputError(["reply contains no JSON object"])
    try:
        value = json.loads(candidate[start : end + 1], parse_constant=_no_constant)
    except json.JSONDecodeError as exc:
        raise OutputError([_json_problem(exc)]) from exc
    if not isinstance(value, dict):
        raise OutputError(["reply is not a JSON object"])
    return value


Validate = Callable[[dict[str, Any]], list[str]]


@dataclass(frozen=True, slots=True)
class StructuredRun:
    output: dict[str, Any]
    model: str | None
    cost_tokens: int | None
    duration_ms: int
    retried: bool
    repairs: list[str] = field(default_factory=list)  # shape fixes applied (`repair`)


def _retry_prompt(prompt: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems[:20])
    return (
        f"{prompt}\n\n## Your previous reply was rejected\n\n{listed}\n\n"
        "Reply again with only the corrected JSON object. No prose, no code fences."
    )


def run_structured(
    runner: ModelRunner,
    prompt: str,
    *,
    tier: Tier,
    validate: Validate,
    images: Sequence[Path] = (),
    repair: Callable[[dict[str, Any]], list[str]] | None = None,
) -> StructuredRun:
    """Run, parse, repair and validate; on failure retry once with the problems appended.

    `repair` mends the parsed output in place before validation and returns what it fixed
    (`app.distillation.domain.repair.repair_blocks` for render-block bodies).

    Raises `OutputError` when the second reply is still unusable.
    """
    runs: list[RunResult] = []
    problems: list[str] = []
    for attempt in range(2):
        result = runner.run(
            prompt if attempt == 0 else _retry_prompt(prompt, problems), tier=tier, images=images
        )
        runs.append(result)
        try:
            output = extract_json(result.text)
        except OutputError as exc:
            problems = exc.problems
            run_log.event("rejected", problems=problems[:20], retrying=attempt == 0)
            continue
        repairs = repair(output) if repair is not None else []
        if repairs:
            run_log.event("repaired", fixes=repairs[:20])
        problems = validate(output)
        if problems:
            run_log.event("rejected", problems=problems[:20], retrying=attempt == 0)
        else:
            run_log.event("accepted", retried=attempt == 1)
            costs = [r.cost_tokens for r in runs if r.cost_tokens is not None]
            return StructuredRun(
                output=output,
                model=result.model,
                cost_tokens=sum(costs) if costs else None,
                duration_ms=sum(r.duration_ms for r in runs),
                retried=attempt == 1,
                repairs=repairs,
            )
    raise OutputError(problems)


Reply = str | Callable[[str], str]


class FakeRunner:
    """Returns canned replies in order (the last one repeats) and records every prompt."""

    def __init__(self, *replies: Reply, model: str = "fake-model-1") -> None:
        if not replies:
            raise ValueError("FakeRunner needs at least one reply")
        self._replies = list(replies)
        self.model = model
        self.calls: list[dict[str, Any]] = []

    def run(self, prompt: str, *, tier: Tier, images: Sequence[Path] = ()) -> RunResult:
        reply = self._replies[min(len(self.calls), len(self._replies) - 1)]
        self.calls.append({"prompt": prompt, "tier": tier, "images": list(images)})
        text = reply(prompt) if callable(reply) else reply
        return RunResult(text=text, model=self.model, cost_tokens=10, duration_ms=1)

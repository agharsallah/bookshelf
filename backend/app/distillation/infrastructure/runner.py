"""Model runtime (D18): a `ModelRunner` seam with two implementations.

`ClaudeCliRunner` is the default. `CursorCliRunner`
(`app.distillation.infrastructure.cursor_runner`) runs the
same prompts through `agent -p` on Cursor's model. Both leave one `model_runs` row, and
`app.distillation.infrastructure.factory.make_runner` picks one from `BOOKSHELF_MODEL_RUNTIME`.

There is no API key in the backend. `ClaudeCliRunner` pipes the rendered prompt to

    claude -p --model <alias> --output-format stream-json --verbose
           --include-partial-messages --no-session-persistence --safe-mode
           --strict-mcp-config --permission-prompts none --tools ""

from a neutral temporary directory, so no project settings, CLAUDE.md, skills, plugins, MCP
servers or tools leak into a prompt that must be self-contained. Vision skills get exactly
one tool, `Read`, scoped to the directories of the images they must open.

The CLI streams one JSON object per line while it runs (`app.distillation.infrastructure.cli_stream`
logs the
reply as it arrives, for the job's run log) and ends with the JSON envelope: the model's
reply is in `result`, the resolved model is the key of `modelUsage`, token counts are in
`usage`. `run_structured` turns the reply into
a validated JSON object, retrying once with the errors appended (§14 Schema gate).

A usage or rate limit (HTTP 429, "You've hit your session limit · resets 8pm") is a
`UsageLimitError`: every run after it would fail the same way until the limit resets, so
the worker pauses the whole queue rather than burning attempts (`app.jobs.worker`).
"""

import json
import subprocess
import tempfile
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from app.distillation.application.model_runner import RunnerError, RunResult, UsageLimitError
from app.distillation.domain.usage_limits import usage_limit_message
from app.distillation.domain.vocabulary import ModelRuntime, Tier
from app.distillation.infrastructure.cli_stream import pump, result_line
from app.distillation.infrastructure.models import cli_alias, cli_effort
from app.distillation.infrastructure.processes import kill_group, tracked
from app.telemetry import run_log

_STDERR_TAIL = 2000


def _limit_error(envelope: dict[str, Any]) -> UsageLimitError | None:
    """A `UsageLimitError` when an error envelope reports a 429 or a limit message."""
    detail = str(envelope.get("result") or "")
    if envelope.get("api_error_status") == 429 or usage_limit_message(detail):
        return UsageLimitError(f"usage limit reached: {(detail or 'HTTP 429')[:500]}")
    return None


def _envelope_error(envelope: dict[str, Any], prefix: str) -> RunnerError:
    """The error an error envelope reports, in its own words (`result`, else the API status
    or subtype): a `UsageLimitError` for a limit, else a `RunnerError` that knows whether
    the model was reached at all (`duration_api_ms` of 0: it was not)."""
    if limit := _limit_error(envelope):
        return limit
    detail = next(
        (envelope[k] for k in ("result", "api_error_status", "subtype") if envelope.get(k)),
        "unknown error",
    )
    reached = envelope.get("duration_api_ms") != 0
    return RunnerError(f"{prefix}: {str(detail)[:500]}", reached_model=reached)


def error_envelope(stdout: str) -> dict[str, Any] | None:
    """The JSON envelope a failed run printed (the CLI exits 1 with one on API errors)."""
    try:
        envelope = json.loads(result_line(stdout))
    except json.JSONDecodeError:
        return None
    return envelope if isinstance(envelope, dict) and envelope.get("is_error") else None


# --- Envelope and reply parsing --------------------------------------------------


def parse_envelope(stdout: str, *, duration_ms: int = 0) -> RunResult:
    """Read the result envelope (alone, or the last line of a stream). Raises `RunnerError`
    on error envelopes."""
    try:
        envelope = json.loads(result_line(stdout))
    except json.JSONDecodeError as exc:
        raise RunnerError(f"CLI printed no JSON envelope: {stdout[:200]!r}") from exc
    if not isinstance(envelope, dict):
        raise RunnerError("CLI envelope is not a JSON object")
    if envelope.get("is_error") or envelope.get("subtype", "success") != "success":
        raise _envelope_error(envelope, "CLI reported an error")
    text = envelope.get("result")
    if not isinstance(text, str):
        raise RunnerError("CLI envelope has no `result` text")
    raw_usage = envelope.get("usage")
    usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
    tokens = [usage.get(k) for k in ("input_tokens", "output_tokens")]
    counted = [t for t in tokens if isinstance(t, int)]
    elapsed = envelope.get("duration_ms")
    return RunResult(
        text=text,
        model=_resolved_model(envelope.get("modelUsage")),
        cost_tokens=sum(counted) if counted else None,
        duration_ms=elapsed if isinstance(elapsed, int) else duration_ms,
        usage=usage,
        cost_usd=_float_or_none(envelope.get("total_cost_usd")),
        api_ms=_int_or_none(envelope.get("duration_api_ms")),
        turns=_int_or_none(envelope.get("num_turns")),
    )


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _float_or_none(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _resolved_model(model_usage: Any) -> str | None:
    """The model that did the work: the `modelUsage` key with the most output tokens."""
    if not isinstance(model_usage, dict) or not model_usage:
        return None

    def output_tokens(name: str) -> int:
        entry = model_usage[name]
        value = entry.get("outputTokens", 0) if isinstance(entry, dict) else 0
        return value if isinstance(value, int) else 0

    return str(max(model_usage, key=output_tokens))


# --- Structured runs with the retry-once rule --------------------------------------


# --- The CLI runner ------------------------------------------------------------------

_slots_lock = threading.Lock()
_slots: threading.BoundedSemaphore | None = None


def cli_slots() -> threading.BoundedSemaphore:
    """Process-wide cap on concurrent CLI processes (`worker_concurrency`)."""
    global _slots
    with _slots_lock:
        if _slots is None:
            _slots = threading.BoundedSemaphore(get_settings().worker_concurrency)
        return _slots


class ClaudeCliRunner:
    """Runs one prompt through `claude -p`. Each call is one fresh, unsaved session."""

    runtime = ModelRuntime.CLAUDE

    def __init__(
        self,
        claude_bin: str | None = None,
        *,
        timeout_seconds: float | None = None,
        slots: threading.BoundedSemaphore | None = None,
        settings: Settings | None = None,
    ) -> None:
        settings = settings or get_settings()
        self._settings = settings
        self.claude_bin = claude_bin or settings.claude_bin
        self.timeout_seconds = timeout_seconds or settings.claude_timeout_seconds
        self._slots = slots

    def argv(self, tier: Tier, images: Sequence[Path] = ()) -> list[str]:
        effort = cli_effort(tier, self._settings)
        argv = [
            self.claude_bin,
            "-p",
            "--model",
            cli_alias(tier, self._settings),
            "--effort",
            effort.value,
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--no-session-persistence",
            "--safe-mode",
            "--strict-mcp-config",
            "--permission-prompts",
            "none",
        ]
        if not images:
            return [*argv, "--tools", ""]
        dirs = sorted({str(Path(p).resolve().parent) for p in images})
        # `--add-dir` is variadic, so it goes last.
        return [*argv, "--tools", "Read", "--allowedTools", "Read", "--add-dir", *dirs]

    def run(self, prompt: str, *, tier: Tier, images: Sequence[Path] = ()) -> RunResult:
        slots = self._slots or cli_slots()
        with slots, tempfile.TemporaryDirectory(prefix="bookshelf-claude-") as cwd:
            started = time.monotonic()
            stdout = self._execute(self.argv(tier, images), prompt, cwd)
            elapsed = int((time.monotonic() - started) * 1000)
        return parse_envelope(stdout, duration_ms=elapsed)

    def _execute(self, argv: list[str], prompt: str, cwd: str) -> str:
        try:
            proc = subprocess.Popen(  # noqa: S603  (argv is built here, never from input)
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                text=True,
                start_new_session=True,  # own process group: a timeout kills the whole tree
            )
        except OSError as exc:
            raise RunnerError(f"cannot start {self.claude_bin!r}: {exc}") from exc
        with tracked(proc):
            stdout, stderr, timed_out = pump(
                proc, prompt, timeout=self.timeout_seconds, kill=lambda: kill_group(proc)
            )
        if timed_out:
            raise RunnerError(f"claude timed out after {self.timeout_seconds}s")
        if stderr.strip():
            run_log.event("stderr", text=run_log.clip(stderr.strip(), _STDERR_TAIL))
        if proc.returncode != 0:
            envelope = error_envelope(stdout or "")
            if envelope is not None:
                raise _envelope_error(envelope, f"claude exited with {proc.returncode}")
            tail = (stderr or stdout or "")[-_STDERR_TAIL:].strip()
            raise RunnerError(f"claude exited with {proc.returncode}: {tail}")
        return stdout


# --- Test double ---------------------------------------------------------------------

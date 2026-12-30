"""What must hold before a build may start, and how a failed check reads."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.builds.domain.checks import PreflightCheck
from app.schemas.build_target import TargetInspection

_SCOPES = re.compile(r"Token scopes:\s*(.*)", re.IGNORECASE)


class Probe(Protocol):
    def which(self, binary: str) -> str | None: ...

    def run(self, argv: Sequence[str], timeout: float) -> tuple[int, str, str]: ...


@dataclass(frozen=True, slots=True)
class Preflight:
    checks: list[PreflightCheck]
    inspection: TargetInspection | None = None  # an existing repository's (§7c)

    @property
    def ready(self) -> bool:
        """No failing error."""
        return all(c.ok or c.level == "warning" for c in self.checks)

    @property
    def errors(self) -> list[PreflightCheck]:
        return [c for c in self.checks if not c.ok and c.level == "error"]


def token_scopes(status: str) -> set[str] | None:
    """The classic token's scopes from `gh auth status`, or None when it lists none
    (a fine-grained token, or an older gh): then the repo creation itself will tell."""
    match = _SCOPES.search(status)
    if match is None:
        return None
    return {s.strip().strip("'\"") for s in match.group(1).split(",") if s.strip()}

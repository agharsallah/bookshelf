"""`builds`: the defaults a new build starts from (docs/BUILDS.md §4)."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
from typing import Any, get_args

from sqlmodel import Session

from app.builds.domain.vocabulary import BuildVisibility
from app.schemas.build_options import (
    CommitStyle,
    Delivery,
    EffortChoice,
    License,
    ModelChoice,
    PushPolicy,
    TestsPolicy,
)
from app.settings.application.store import read, save


@dataclass(frozen=True, slots=True)
class AdvancedDefaults:
    """The defaults of `options.advanced` a new build starts from (docs/BUILDS.md §7)."""

    model: ModelChoice = "auto"
    effort: EffortChoice = "auto"
    plan_model: ModelChoice = "auto"
    commit_style: CommitStyle = "milestone"
    tests: TestsPolicy = "each_milestone"
    license: License = "none"
    delivery: Delivery = "push_main"
    push: PushPolicy = "each_commit"


_ADVANCED_CHOICES: dict[str, tuple[str, ...]] = {
    f.name: get_args(f.type) for f in fields(AdvancedDefaults)
}


def _advanced(stored: Any) -> AdvancedDefaults:
    """Stored advanced defaults; a value no longer allowed falls back to its default."""
    if not isinstance(stored, dict):
        return AdvancedDefaults()
    kept = {k: v for k, v in stored.items() if v in _ADVANCED_CHOICES.get(k, ())}
    return AdvancedDefaults(**kept)


@dataclass(frozen=True, slots=True)
class BuildDefaults:
    """What a new build starts from (docs/BUILDS.md §4), before its preset and its form:
    the GitHub `owner` (`None`: the signed-in gh account), visibility, attribution, whether
    the README links the paper, and the default limits."""

    owner: str | None = None
    visibility: BuildVisibility = BuildVisibility.PRIVATE
    claude_attribution: bool = False
    link_paper: bool = True
    max_minutes: int = 90
    max_commits: int = 30
    max_budget_usd: float | None = None
    advanced: AdvancedDefaults = AdvancedDefaults()


_BUILD_FIELDS = {f.name for f in fields(BuildDefaults)}


def build_defaults(session: Session) -> BuildDefaults:
    """The stored defaults; a value that no longer validates falls back to its default."""
    stored = read(session, "builds")
    if not isinstance(stored, dict):
        return BuildDefaults()
    known = {k: v for k, v in stored.items() if k in _BUILD_FIELDS}
    known["advanced"] = _advanced(known.get("advanced"))
    try:
        known["visibility"] = BuildVisibility(known.get("visibility", "private"))
        return BuildDefaults(**known)
    except (TypeError, ValueError):
        return BuildDefaults(advanced=known["advanced"])


def set_build_defaults(session: Session, changes: Mapping[str, Any]) -> BuildDefaults:
    """Merge `changes` (already validated by the wire schema) into the stored defaults;
    `advanced` merges key by key."""
    current = build_defaults(session)
    plain = {k: v for k, v in changes.items() if k in _BUILD_FIELDS and k != "advanced"}
    advanced = replace(current.advanced, **dict(changes.get("advanced") or {}))
    merged = replace(current, **plain, advanced=advanced)
    save(session, "builds", {**asdict(merged), "visibility": merged.visibility.value})
    return merged

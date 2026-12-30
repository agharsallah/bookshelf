"""How far a build is, why it stopped, and where its repository goes.

Each enum mirrors a `check (... in (...))` constraint in `supabase/migrations/`; change both in
the same commit.
"""

from enum import StrEnum


class BuildState(StrEnum):
    PLANNING = "planning"
    PLANNED = "planned"
    BUILDING = "building"
    STOPPING = "stopping"
    DONE = "done"
    STOPPED = "stopped"
    FAILED = "failed"

    @property
    def is_live(self) -> bool:
        """A job is working on it: the UI polls, and it cannot be deleted."""
        return self in (BuildState.PLANNING, BuildState.BUILDING, BuildState.STOPPING)


class StopReason(StrEnum):
    GOAL_REACHED = "goal_reached"
    MAX_MINUTES = "max_minutes"
    MAX_COMMITS = "max_commits"
    MAX_BUDGET = "max_budget"
    USER = "user"
    AGENT_GAVE_UP = "agent_gave_up"
    ERROR = "error"


class BuildVisibility(StrEnum):
    """Where the repo goes: a GitHub repo (private or public), or nowhere (`local`)."""

    PRIVATE = "private"
    PUBLIC = "public"
    LOCAL = "local"

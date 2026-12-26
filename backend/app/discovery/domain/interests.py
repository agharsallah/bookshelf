"""What you want to read: the settings of a digest, stored in `discovery_profiles.interests`."""

import re
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

PROVEN_MONTHS = (1, 3, 6, 12, 24)

Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Category = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z\-]+(\.[A-Za-z\-]{2,17})?$")
]


def known_period(months: int) -> int:
    if months not in PROVEN_MONTHS:
        raise ValueError(f"must be one of {', '.join(map(str, PROVEN_MONTHS))}")
    return months


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Word  # shown, and searched on OpenAlex
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""

    @property
    def text(self) -> str:
        """What is embedded to compare a paper with this topic."""
        return f"{self.name}. {self.description}".strip()


class Goal(BaseModel):
    """Something you are working on: a project, a decision, a question."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: Word
    detail: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""

    @property
    def text(self) -> str:
        return f"{self.title}. {self.detail}".strip()


class Interests(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = True  # the daily run; a run by hand always works
    # Local time. arXiv rebuilds its feed about 07:15 CET: earlier reads the day before.
    run_at: Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")] = "08:00"
    topics: Annotated[tuple[Topic, ...], Field(min_length=1, max_length=12)]
    # What you read for. Papers are compared with these too, and related to them.
    goals: Annotated[tuple[Goal, ...], Field(max_length=5)] = ()
    categories: Annotated[tuple[Category, ...], Field(min_length=1, max_length=20)]
    boost_keywords: Annotated[tuple[Word, ...], Field(max_length=40)] = ()
    block_keywords: Annotated[tuple[Word, ...], Field(max_length=40)] = ()
    authors: Annotated[tuple[Word, ...], Field(max_length=60)] = ()  # followed
    new_per_run: Annotated[int, Field(ge=0, le=15)] = 5
    proven_per_run: Annotated[int, Field(ge=0, le=15)] = 3
    proven_months: int = 12
    wildcard: bool = True  # one strong New paper outside the topics

    @field_validator("proven_months")
    @classmethod
    def _known_period(cls, value: int) -> int:
        return known_period(value)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.new_per_run + self.proven_per_run < 1:
            raise ValueError("a digest needs at least one paper")
        names = [re.sub(r"\s+", " ", t.name.lower()) for t in self.topics]
        if len(set(names)) != len(names):
            raise ValueError("topic names must be different")
        names += [re.sub(r"\s+", " ", g.title.lower()) for g in self.goals]
        if len(set(names)) != len(names):
            raise ValueError("a goal must not have the name of another goal or of a topic")
        return self


DEFAULT_INTERESTS = Interests(
    topics=(
        Topic(
            name="LLM agents",
            description="Agents that plan, use tools and memory, and work together; "
            "agent harnesses, reliability and safety.",
        ),
        Topic(
            name="LLM reasoning",
            description="How language models reason: training, reinforcement learning, "
            "test-time compute, planning and verification.",
        ),
        Topic(
            name="retrieval augmented generation",
            description="Retrieval, search, embeddings, reranking and grounding answers "
            "in documents.",
        ),
        Topic(
            name="LLM evaluation",
            description="Benchmarks, judges, robustness and measuring what models can do.",
        ),
        Topic(
            name="AI engineering",
            description="Building with language models in production: serving, cost, "
            "context management, coding assistants, observability.",
        ),
    ),
    categories=("cs.AI", "cs.CL", "cs.LG", "cs.CV", "cs.IR", "cs.MA", "cs.SE"),
)

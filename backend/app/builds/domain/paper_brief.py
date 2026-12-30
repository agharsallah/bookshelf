"""The paper as an agent reads it: PAPER.md, section by section."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.builds.domain import context_sections as render
from app.builds.domain.context_sections import clean_text
from app.distillation.domain.vocabulary import Review

# The sections of docs/PAPER.md, in order: (key, title). `options.context.sections` keeps a
# subset by key (docs/BUILDS.md §7, `ContextSectionKey`).
SECTIONS: tuple[tuple[str, str], ...] = (
    ("tldr", "TL;DR"),
    ("question", "The question"),
    ("core_ideas", "Core ideas"),
    ("how_it_works", "How it works"),
    ("equations", "Key equations"),
    ("setup", "Setup"),
    ("results", "Key numbers and results"),
    ("claims", "Claims"),
    ("limitations", "Limitations and open questions"),
)


@dataclass(frozen=True, slots=True)
class PaperBrief:
    """Everything the shelf knows about a paper that a build can use (cites still in)."""

    slug: str
    title: str
    authors: tuple[str, ...] = ()
    year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    links: tuple[tuple[str, str], ...] = ()  # (label, url)
    card: dict[str, Any] | None = None
    card_review: Review | None = None
    claims: list[dict[str, Any]] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)
    explainer: dict[str, Any] | None = None
    explainer_level: str | None = None

    @property
    def card_approved(self) -> bool:
        return self.card is not None and self.card_review is Review.APPROVED


@dataclass(frozen=True, slots=True)
class Section:
    key: str
    title: str
    markdown: str  # the body, without its `## title`
    words: int


def word_count(text: str) -> int:
    return len(text.split())


def paper_sections(brief: PaperBrief) -> list[Section]:
    """All nine sections in `SECTIONS` order, empty ones included (`markdown == ""`)."""
    card, explainer = brief.card or {}, brief.explainer or {}
    bodies = {
        "tldr": render.spans(card.get("tldr")) or clean_text(brief.abstract or ""),
        "question": render.spans(card.get("question")),
        "core_ideas": render.core_ideas(card),
        "how_it_works": render.how_it_works(card, explainer),
        "equations": render.equations(explainer),
        "setup": render.setup(card),
        "results": render.results(card, brief.results),
        "claims": render.claims(brief.claims),
        "limitations": render.limitations(card),
    }
    return [Section(key, title, bodies[key], word_count(bodies[key])) for key, title in SECTIONS]


def render_header(brief: PaperBrief, *, link_paper: bool) -> str:
    """The title line: the paper named and linked, or a neutral one without `link_paper`."""
    if not link_paper:
        return "# The paper's core ideas"
    byline = ", ".join(brief.authors)
    when = " · ".join(str(x) for x in (brief.venue, brief.year) if x)
    lines = [f"# {brief.title}", "", " · ".join(x for x in (byline, when) if x)]
    if brief.links:
        lines += ["", " · ".join(f"[{label}]({url})" for label, url in brief.links)]
    return "\n".join(lines).rstrip()


def render_paper_md(
    brief: PaperBrief, *, link_paper: bool, sections: Iterable[str] | None = None
) -> str:
    """`docs/PAPER.md`: the paper's core ideas, no citations. `sections` keeps those keys
    (None: all); a section without data is left out either way. `link_paper` names and
    links the paper in the title."""
    keep = None if sections is None else set(sections)
    body = [
        f"## {s.title}\n\n{s.markdown}"
        for s in paper_sections(brief)
        if s.markdown and (keep is None or s.key in keep)
    ]
    return "\n\n".join([render_header(brief, link_paper=link_paper), *body]) + "\n"

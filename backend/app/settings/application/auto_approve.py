"""`auto_approve`: whether a skill's fresh artifact is approved on arrival instead of waiting for
a review (`app.distillation.application.auto_approval`): `off`, `passing` (only drafts that passed
every soft gate) or `all` (`needs_review` too).
"""

from typing import Literal, get_args

from sqlmodel import Session

from app.distillation.domain.vocabulary import Review
from app.settings.application.store import read, save

AutoApprove = Literal["off", "passing", "all"]

AUTO_APPROVE_MODES: tuple[AutoApprove, ...] = get_args(AutoApprove)

# What each mode approves on arrival; anything else waits for a person.
_APPROVES: dict[str, frozenset[Review]] = {
    "off": frozenset(),
    "passing": frozenset({Review.DRAFT}),
    "all": frozenset({Review.DRAFT, Review.NEEDS_REVIEW}),
}


def auto_approve(session: Session) -> AutoApprove:
    stored = read(session, "auto_approve")
    return stored if stored in AUTO_APPROVE_MODES else "off"


def set_auto_approve(session: Session, mode: AutoApprove) -> None:
    save(session, "auto_approve", mode)


def approves(mode: AutoApprove, review: Review) -> bool:
    """Whether `mode` approves an artifact the gates stored as `review`."""
    return review in _APPROVES[mode]

"""Your interests: one stored profile, created with the defaults on first change."""

from typing import Any

from pydantic import ValidationError
from sqlmodel import Session, select

from app.discovery.domain.interests import DEFAULT_INTERESTS, Interests
from app.models import DiscoveryProfile, DiscoveryRun
from app.services.errors import InvalidInputError

PROFILE = "default"


def get_profile(session: Session) -> DiscoveryProfile | None:
    return session.exec(select(DiscoveryProfile).where(DiscoveryProfile.name == PROFILE)).first()


def is_set_up(session: Session, last_run: DiscoveryRun | None) -> bool:
    """Whether you have used Discover here: only then may the daily run start by itself."""
    return last_run is not None or get_profile(session) is not None


def get_interests(session: Session) -> Interests:
    profile = get_profile(session)
    return Interests.model_validate(profile.interests) if profile else DEFAULT_INTERESTS


def save_interests(session: Session, interests: Interests) -> DiscoveryProfile:
    """Replace the interests; a pending proposal was made for the old ones, so it goes. Commits."""
    profile = get_profile(session) or DiscoveryProfile(name=PROFILE, interests={})
    profile.interests = interests.model_dump(mode="json")
    profile.proposal = None
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return profile


def update_interests(session: Session, changes: dict[str, Any]) -> DiscoveryProfile:
    """Change only the fields given; the result is validated as a whole."""
    merged = get_interests(session).model_dump(mode="json") | changes
    try:
        interests = Interests.model_validate(merged)
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in ("interests", *first["loc"]))
        raise InvalidInputError(f"{field}: {first['msg']}", field=field) from exc
    return save_interests(session, interests)

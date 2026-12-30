"""Server-side settings: which study material a distilled document makes on its own,
whether a skill's new artifact is approved without a review, the build defaults, and when
the pills feed composes pills on its own."""

from collections.abc import Mapping

from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.api.deps import SessionDep, SettingsDep
from app.api.pipeline import SkillsDirDep
from app.core.security import require_api_key
from app.distillation.domain.skill import Skill
from app.distillation.infrastructure.skills import load_catalogue
from app.papers.application.profile import PAPER_DERIVES
from app.schemas.settings import (
    AutoDeriveChoice,
    AutoDerivePublic,
    BuildsSettings,
    PillsSettings,
    SettingsPublic,
    SettingsUpdate,
)
from app.settings.application.auto_approve import auto_approve, set_auto_approve
from app.settings.application.auto_derive import (
    GROUPS,
    eligible,
    set_auto_derive,
    stored_auto_derive,
)
from app.settings.application.build_defaults import build_defaults, set_build_defaults
from app.settings.application.pills_settings import pills_settings, set_pills_settings

router = APIRouter(prefix="/settings", tags=["settings"])

# What a paper made before this was a setting: its by-products, all of them.
PAPER_DEFAULT = [d.skill for d in PAPER_DERIVES]


def _view(
    session: Session, catalogue: Mapping[str, Skill], *, database_admin: bool
) -> SettingsPublic:
    stored = stored_auto_derive(session)
    groups = {}
    for group in GROUPS:
        on = set(stored.get(group, PAPER_DEFAULT if group == "paper" else []))
        groups[group] = [
            AutoDeriveChoice(skill=name, description=skill.meta.description, enabled=name in on)
            for name, skill in sorted(eligible(catalogue, group).items())
        ]
    return SettingsPublic(
        auto_derive=AutoDerivePublic(**groups),
        auto_approve=auto_approve(session),
        builds=BuildsSettings.model_validate(build_defaults(session)),
        pills=PillsSettings.model_validate(pills_settings(session)),
        database_admin=database_admin,
    )


@router.get("", response_model=SettingsPublic, summary="Get the settings")
def get_settings(
    session: SessionDep, settings: SettingsDep, skills_dir: SkillsDirDep
) -> SettingsPublic:
    return _view(session, load_catalogue(skills_dir), database_admin=settings.database_admin)


@router.patch(
    "",
    response_model=SettingsPublic,
    dependencies=[Depends(require_api_key)],
    summary="Change the settings",
    description="`auto_derive.book` / `.paper` replace that group's list of skills to queue "
    "once a document is distilled (`422` for one it cannot run on its own); a group left "
    "out is unchanged. Applies to documents distilled from now on. `auto_approve` sets "
    "which new skill artifacts are approved without a review (`off` · `passing` · `all`); "
    "artifacts already waiting are left as they are. `builds` merges into the defaults a new "
    "build starts from (fields left out are unchanged). `pills` merges the same way: "
    "`auto_generate` (a low feed queues make-pills on its own) and `max_chapters_per_day`.",
)
def update_settings(
    body: SettingsUpdate, session: SessionDep, settings: SettingsDep, skills_dir: SkillsDirDep
) -> SettingsPublic:
    catalogue = load_catalogue(skills_dir)
    if body.auto_derive is not None:
        lists = body.auto_derive.model_dump(exclude_none=True)
        set_auto_derive(session, lists, catalogue)
    if body.auto_approve is not None:
        set_auto_approve(session, body.auto_approve)
    if body.builds is not None:
        set_build_defaults(session, body.builds.changes())
    if body.pills is not None:
        set_pills_settings(session, body.pills.model_dump(exclude_none=True))
    return _view(session, catalogue, database_admin=settings.database_admin)

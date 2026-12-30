"""Skill packages (D5): load `skills/<name>/{meta.yaml,SKILL.md,schema.json}` and render prompts.

The contract lives in `skills/README.md`. One SKILL.md serves two entry points: Claude Code
reads it as an interactive skill; the batch runner strips the frontmatter and the
`<!-- interactive:start/end -->` section, then appends `## Input` and the selector JSON.
"""

import json
import logging
from functools import lru_cache
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import ValidationError

from app.distillation.domain.skill import Skill, SkillError, SkillMeta

logger = logging.getLogger(__name__)


_PACKAGE_FILES = ("meta.yaml", "SKILL.md", "schema.json")

# What a package's files looked like when read: (mtime in ns, size) of each.
_Stamp = tuple[tuple[int, int], ...]


def load_skill(directory: Path) -> Skill:
    """Load and check one package. Raises `SkillError` with the reason.

    A package is parsed and checked once, then again only when one of its files changes, so
    an edited skill still applies at once. Callers share the result: never mutate `schema`.
    """
    try:
        stats = [(directory / name).stat() for name in _PACKAGE_FILES]
    except OSError as exc:
        raise SkillError(f"{directory.name}: {exc}") from exc
    return _load_skill(directory, tuple((s.st_mtime_ns, s.st_size) for s in stats))


@lru_cache(maxsize=256)
def _load_skill(directory: Path, stamp: _Stamp) -> Skill:
    """`load_skill` for one state of the files. `stamp` is only part of the cache key."""
    try:
        raw_meta = yaml.safe_load((directory / "meta.yaml").read_text(encoding="utf-8"))
        prompt = (directory / "SKILL.md").read_text(encoding="utf-8")
        schema = json.loads((directory / "schema.json").read_text(encoding="utf-8"))
        meta = SkillMeta.model_validate(raw_meta)
        Draft202012Validator.check_schema(schema)
    except (OSError, yaml.YAMLError, json.JSONDecodeError, ValidationError, SchemaError) as exc:
        raise SkillError(f"{directory.name}: {exc}") from exc
    if meta.name != directory.name:
        raise SkillError(f"{directory.name}: meta.yaml name is {meta.name!r}")
    if meta.job_kind is not None and meta.artifact_type is None:
        raise SkillError(f"{directory.name}: a job-backed skill needs an artifact_type")
    return Skill(meta=meta, directory=directory, prompt=prompt, schema=schema)


def load_catalogue(skills_dir: Path) -> dict[str, Skill]:
    """Every valid package under `skills_dir`, by name. Broken ones are logged and skipped,
    so one malformed skill cannot stop the worker from running the others."""
    catalogue: dict[str, Skill] = {}
    if not skills_dir.is_dir():
        return catalogue
    for directory in sorted(p for p in skills_dir.iterdir() if (p / "meta.yaml").is_file()):
        try:
            skill = load_skill(directory)
        except SkillError as exc:
            logger.warning("Skipping invalid skill package", extra={"error": str(exc)})
            continue
        catalogue[skill.name] = skill
    return catalogue

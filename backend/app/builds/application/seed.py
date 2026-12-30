"""The build repository's first commit: README, the paper's ideas, the approved plan.

The render functions are pure (plan dict → markdown); `seed_repo` writes the files it is
given and commits. Which files those are is `app.builds.application.workspace_files.seed_files`, the
same renderer the context preview uses (docs/BUILDS.md B11).

Whether the paper is named follows `link_paper`: without it neither the README nor the seed
commit mention its title, so an experiment can stay unattributed. The *Built with Claude
Code* line follows `coauthor` (the attribution setting).
"""

from collections.abc import Mapping
from pathlib import Path

from app.builds.domain.seed_files import seed_message
from app.builds.infrastructure.git import Git


def seed_repo(
    git: Git, files: Mapping[str, str], *, title: str, link_paper: bool, coauthor: bool,
    folder: str | None = None,
) -> str:  # fmt: skip
    """Write `files` (path → text, already under `folder` when there is one) into `git.cwd`
    and make the seed commit. → its sha."""
    root = Path(git.cwd)
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if text.endswith("\n") else f"{text}\n", "utf-8")
    message = seed_message(title, link_paper=link_paper, folder=folder)
    return git.commit_all(message, coauthor=coauthor)

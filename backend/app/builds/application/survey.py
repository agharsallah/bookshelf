"""What a build is told about an existing repository (docs/BUILDS.md B20, B21).

    survey_local(path, base_branch=…)     from the git object store at the base branch, never
                                          the working tree (your uncommitted work is yours)
    survey_github(gh, full_name, base)    through `gh api` (the tree, then each file), no clone
    render_survey_md(survey, …)           the one markdown the planner input, the kickoff and
                                          the context view's Repository tab all show

A survey is the tree to depth 2 (at most 200 entries, folders end with `/`), the stack
detected from file names (pyproject.toml, package.json, Cargo.toml… to depth 3), the README
excerpt (≤ 4000 chars), and the repository's own agent instructions (CLAUDE.md, AGENTS.md at
the root and in each parent of the target folder, .github/copilot-instructions.md; ≤ 8000
chars each). Both sources reduce to `(type, path)` entries plus a `read(path)`, so one pure
function (`survey_from`) builds it.
"""

from collections.abc import Callable
from pathlib import Path

from app.builds.domain.repository_survey import (
    Entries,
    detect_stack,
    instruction_paths,
    survey_tree,
)
from app.builds.infrastructure.git import Git, GitError
from app.builds.infrastructure.github import GitHub
from app.schemas.build_target import InstructionFile, RepoSurvey

README_CHARS = 4000
INSTRUCTION_CHARS = 8000


Read = Callable[[str], str | None]


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1].rstrip()}…"


def survey_from(entries: Entries, read: Read, *, folder: str | None = None) -> RepoSurvey:
    """The survey of a repository given its entries and a way to read one file."""
    files = {path for kind, path in entries if kind == "blob"}
    stack, toolchains = detect_stack(files)
    readme_path = next((p for p in sorted(files) if "/" not in p
                        and p.lower() in ("readme.md", "readme")), None)  # fmt: skip
    readme = read(readme_path) if readme_path else None
    instructions = []
    for path in instruction_paths(files, folder):
        if (text := read(path)) is not None and text.strip():
            instructions.append(InstructionFile(path=path, text=_cut(text, INSTRUCTION_CHARS)))
    return RepoSurvey(
        tree=survey_tree(entries), stack=stack,
        readme=_cut(readme, README_CHARS) if readme and readme.strip() else None,
        instructions=instructions, toolchains=toolchains,  # type: ignore[arg-type]
    )  # fmt: skip


def survey_local(
    path: Path | str, *, base_branch: str, folder: str | None = None, git_bin: str = "git"
) -> RepoSurvey:
    """A local repository at `base_branch`, read from git's object store. Raises
    `GitError` when the branch cannot be read."""
    git = Git(git_bin, Path(path))
    ref = f"refs/heads/{base_branch}"
    if not git.ref_exists(ref):
        raise GitError(f"no branch {base_branch!r} in {path}")
    return survey_from(git.ls_tree(ref), lambda p: git.show_file(ref, p), folder=folder)


def survey_github(
    gh: GitHub, full_name: str, base_branch: str, *, folder: str | None = None
) -> RepoSurvey:
    """A GitHub repository at `base_branch`, through the API (no clone)."""
    return survey_from(
        gh.tree(full_name, base_branch),
        lambda p: gh.file(full_name, p, base_branch),
        folder=folder,
    )

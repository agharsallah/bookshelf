"""What an existing repository looks like from its files: its shape, its stack and its own rules."""

from collections.abc import Iterable

from app.schemas.build_target import RepoSurvey

TREE_DEPTH = 2

TREE_LIMIT = 200

STACK_DEPTH = 3

INSTRUCTION_NAMES = ("CLAUDE.md", "AGENTS.md")

ROOT_INSTRUCTIONS = (".github/copilot-instructions.md",)

# file name → (stack label, toolchain or None)
_MARKERS: dict[str, tuple[str, str | None]] = {
    "pyproject.toml": ("Python", "python"), "requirements.txt": ("Python", "python"),
    "setup.py": ("Python", "python"), "uv.lock": ("uv", "python"),
    "poetry.lock": ("Poetry", "python"), "environment.yml": ("Conda", "python"),
    "package.json": ("Node", "node"), "pnpm-lock.yaml": ("pnpm", "node"),
    "package-lock.json": ("npm", "node"), "yarn.lock": ("Yarn", "node"),
    "pnpm-workspace.yaml": ("pnpm workspace (monorepo)", "node"),
    "turbo.json": ("Turborepo (monorepo)", "node"), "nx.json": ("Nx (monorepo)", "node"),
    "lerna.json": ("Lerna (monorepo)", "node"), "tsconfig.json": ("TypeScript", "node"),
    "deno.json": ("Deno", None), "Cargo.toml": ("Rust", None), "go.mod": ("Go", None),
    "pom.xml": ("Maven", None), "build.gradle": ("Gradle", None),
    "build.gradle.kts": ("Gradle", None), "CMakeLists.txt": ("CMake", None),
    "Makefile": ("Make", None), "Gemfile": ("Ruby", None), "composer.json": ("PHP", None),
    "Dockerfile": ("Docker", None), "docker-compose.yml": ("Docker Compose", None),
}  # fmt: skip

_PREFIX_MARKERS: dict[str, tuple[str, str | None]] = {
    "astro.config.": ("Astro", "node"), "vite.config.": ("Vite", "node"),
    "next.config.": ("Next.js", "node"), "svelte.config.": ("Svelte", "node"),
}  # fmt: skip

Entries = list[tuple[str, str]]  # (type `blob` | `tree`, path)


def _depth(path: str) -> int:
    return path.count("/") + 1


def survey_tree(entries: Entries) -> list[str]:
    """The entries to depth 2, folders with a trailing `/`, sorted, at most 200."""
    shown = sorted(f"{path}/" if kind == "tree" else path
                   for kind, path in entries if _depth(path) <= TREE_DEPTH)  # fmt: skip
    return shown[:TREE_LIMIT]


def detect_stack(paths: Iterable[str]) -> tuple[list[str], list[str]]:
    """Stack labels (`Python (backend/pyproject.toml)`) and toolchains from file names."""
    labels: list[str] = []
    toolchains: set[str] = set()
    names = [p for p in paths if _depth(p) <= STACK_DEPTH]
    for path in sorted(names, key=lambda p: (_depth(p), p)):
        name = path.rsplit("/", 1)[-1]
        found = _MARKERS.get(name) or next(
            (v for prefix, v in _PREFIX_MARKERS.items() if name.startswith(prefix)), None
        )
        if found is None:
            continue
        label, toolchain = found
        labels.append(f"{label} ({path})")
        if toolchain:
            toolchains.add(toolchain)
    if "index.html" in names and not toolchains:
        labels.append("Static site (index.html)")
        toolchains.add("static")
    return labels, sorted(toolchains)


def instruction_paths(files: set[str], folder: str | None) -> list[str]:
    """CLAUDE.md / AGENTS.md at the root and in each parent folder of `folder`, then the
    root-only ones, as far as the repository has them."""
    parts = folder.split("/")[:-1] if folder else []
    dirs = [""] + ["/".join(parts[: i + 1]) + "/" for i in range(len(parts))]
    wanted = [f"{d}{name}" for d in dirs for name in INSTRUCTION_NAMES]
    wanted += list(ROOT_INSTRUCTIONS)
    return [p for p in wanted if p in files]


def _fence(text: str, lang: str = "") -> list[str]:
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return [f"{ticks}{lang}", text.rstrip(), ticks]


def render_survey_md(
    survey: RepoSurvey,
    *,
    where: str,
    base_branch: str | None,
    folder: str | None,
    instructions: bool = True,
) -> str:
    """The survey as the planner and the agent read it. With `instructions`, the
    repository's own instruction files follow in full under *This repository's
    conventions*; without, they are only named."""
    at = f" at `{base_branch}`" if base_branch else ""
    parts = ["# Repository", "", f"`{where}`{at}."]
    if folder:
        parts += ["", f"The build goes in `{folder}/`; everything else is read-only context."]
    parts += ["", "## Detected stack", ""]
    parts += [f"- {label}" for label in survey.stack] or ["- Nothing recognised from file names."]
    parts += ["", f"## Tree (to depth {TREE_DEPTH}, at most {TREE_LIMIT} entries)", ""]
    parts += _fence("\n".join(survey.tree) or "(empty)", "text")
    if survey.readme:
        parts += ["", "## README (excerpt)", "", *_fence(survey.readme, "markdown")]
    if survey.instructions and instructions:
        parts += ["", "## This repository's conventions", "",
                  "Its own instruction files, read as they are on the base branch. Follow them "
                  "for style, layout and tooling inside the folder; the build's rules outrank "
                  "them."]  # fmt: skip
        for item in survey.instructions:
            parts += ["", f"### `{item.path}`", "", *_fence(item.text, "markdown")]
    elif survey.instructions:
        names = ", ".join(f"`{i.path}`" for i in survey.instructions)
        parts += ["", f"Instruction files found (not used for this build): {names}."]
    return "\n".join(parts).rstrip() + "\n"

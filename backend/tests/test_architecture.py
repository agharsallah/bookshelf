"""The layers point inward: api → application → domain, with infrastructure at the edge.

Read from the source, so an import inside a function counts too. An import under
`TYPE_CHECKING` does not: it names a type and couples nothing at run time.
"""

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest

APP = Path(__file__).parents[1] / "app"
# What a business rule must not need: databases, the web, model runtimes, file parsers.
OUTSIDE = {
    "sqlmodel", "sqlalchemy", "psycopg", "alembic", "fastapi", "starlette", "uvicorn", "httpx",
    "qdrant_client", "fastembed", "pymupdf", "lxml", "bs4", "trafilatura", "ebooklib",
    "subprocess", "socket",
}  # fmt: skip
WEB_AND_VECTORS = {"fastapi", "starlette", "uvicorn", "httpx", "qdrant_client", "fastembed"}
# Ports live with the use cases that call them; the adapters below implement one.
PORTS = {"app.distillation.application.model_runner"}


def _name(path: Path) -> str:
    parts = ("app", *path.relative_to(APP).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


MODULES = {_name(path): path for path in APP.rglob("*.py")}


def _statements(node: ast.AST) -> Iterator[ast.Import | ast.ImportFrom]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.If) and "TYPE_CHECKING" in ast.dump(child.test):
            continue
        if isinstance(child, ast.Import | ast.ImportFrom):
            yield child
        yield from _statements(child)


@cache
def _imports(module: str) -> frozenset[str]:
    found: set[str] = set()
    for statement in _statements(ast.parse(MODULES[module].read_text())):
        if isinstance(statement, ast.Import):
            found.update(alias.name for alias in statement.names)
        elif statement.module:
            for alias in statement.names:
                inner = f"{statement.module}.{alias.name}"
                found.add(inner if inner in MODULES else statement.module)
    return frozenset(found)


def _layer(module: str) -> str | None:
    parts = module.split(".")
    return parts[2] if len(parts) > 2 else None


def _in_layer(layer: str) -> list[str]:
    return sorted(m for m in MODULES if _layer(m) == layer)


def _reached(module: str) -> dict[str, str]:
    """Everything `module` needs to run → the module that asks for it."""
    reached: dict[str, str] = {}
    waiting = [module]
    while waiting:
        current = waiting.pop()
        for name in _imports(current):
            if name not in reached:
                reached[name] = current
                if name in MODULES:
                    waiting.append(name)
    return reached


def test_every_layer_is_found():
    assert all(_in_layer(layer) for layer in ("domain", "application", "infrastructure"))


@pytest.mark.parametrize("context", sorted({m.split(".")[1] for m in _in_layer("domain")}))
def test_the_domain_runs_without_databases_frameworks_or_the_network(context: str):
    wrong = [
        f"{module} needs {name} (through {asker})"
        for module in _in_layer("domain")
        if module.split(".")[1] == context
        for name, asker in _reached(module).items()
        if name.split(".")[0] in OUTSIDE or _layer(name) in ("application", "infrastructure")
    ]
    assert wrong == []


def test_the_use_cases_do_not_know_the_web_or_the_vector_store():
    wrong = [
        f"{module} imports {name}"
        for module in _in_layer("application")
        for name in _imports(module)
        if name.split(".")[0] in WEB_AND_VECTORS
    ]
    assert wrong == []


def test_infrastructure_depends_on_the_domain_and_on_ports_only():
    wrong = [
        f"{module} imports {name}"
        for module in _in_layer("infrastructure")
        for name in _imports(module)
        if _layer(name) == "application" and name not in PORTS
    ]
    assert wrong == []


def test_only_the_app_itself_knows_its_routes():
    wrong = [
        f"{module} imports {name}"
        for module in MODULES
        if module != "app.main" and not module.startswith("app.api")
        for name in _imports(module)
        if name.startswith("app.api")
    ]
    assert wrong == []

"""Package boundaries between magistrate-contracts, the core and Chronicle (ADR-0001).

- `magistrate_contracts` never imports `magistrate` (or any other workspace member).
- No workspace package imports Chronicle (`chronicle`, `chronicle_*`), not even for typing.
- `magistrate-contracts` only declares dependencies from an allow-list (CT-01).
- No distribution declares a Chronicle distribution as a dependency.
- Neither the core nor the contracts import `magistrate_api`, and the `magistrate` distribution
  declares no database or HTTP server dependency (the CLI and the Action stay lean).
- The core never imports the example metric plugin (`example_metrics`): plugins reach it only
  through entry points.
"""

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass
from importlib.metadata import requires
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_SRC = REPO_ROOT / "packages" / "contracts" / "src"
CORE_SRC = REPO_ROOT / "packages" / "core" / "src"
API_SRC = REPO_ROOT / "apps" / "api" / "src"

# Top-level modules that magistrate_contracts must not import: the other workspace members.
CONTRACTS_FORBIDDEN = frozenset({"magistrate", "magistrate_api"})

# Distributions magistrate-contracts may depend on (CT-01: only Pydantic).
CONTRACTS_ALLOWED_DEPENDENCIES = frozenset({"pydantic"})

# Distributions the core must not pull in: a database or an HTTP server belongs to magistrate-api.
CORE_FORBIDDEN_DEPENDENCIES = frozenset({"sqlalchemy", "alembic", "psycopg", "fastapi", "uvicorn"})

CHRONICLE_PREFIX = "chronicle"


@dataclass(frozen=True)
class Violation:
    path: Path
    line: int
    module: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: forbidden import `{self.module}`"


def iter_absolute_imports(source: str) -> Iterator[tuple[int, str]]:
    """Yield `(line, module)` for every absolute import, anywhere in the module.

    Walking the whole tree means imports inside functions and `if TYPE_CHECKING:`
    blocks count too. Relative imports stay inside their own package and are skipped.
    """
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.lineno, node.module


def is_chronicle(module: str) -> bool:
    return module.split(".", 1)[0].startswith(CHRONICLE_PREFIX)


def find_violations(
    src: Path, forbidden_top_level: frozenset[str], root: Path = REPO_ROOT
) -> list[Violation]:
    """Return every import under `src` of a forbidden top-level module or of Chronicle.

    Paths in the violations are relative to `root`.
    """
    violations = []
    for path in sorted(src.rglob("*.py")):
        for line, module in iter_absolute_imports(path.read_text(encoding="utf-8")):
            if module.split(".", 1)[0] in forbidden_top_level or is_chronicle(module):
                violations.append(Violation(path.relative_to(root), line, module))
    return violations


def declared_dependencies(distribution: str) -> set[str]:
    """Return the normalized names of every requirement the distribution declares."""
    names = set()
    for requirement in requires(distribution) or []:
        match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", requirement)
        assert match, f"unparseable requirement {requirement!r} in {distribution}"
        names.add(re.sub(r"[-_.]+", "-", match.group()).lower())
    return names


# ------------------------------------------------------------------ the real workspace


def test_contracts_import_neither_the_core_nor_chronicle() -> None:
    violations = find_violations(CONTRACTS_SRC, CONTRACTS_FORBIDDEN)

    assert not violations, "\n".join(map(str, violations))


def test_core_does_not_import_chronicle_or_the_api() -> None:
    violations = find_violations(CORE_SRC, frozenset({"magistrate_api"}))

    assert not violations, "\n".join(map(str, violations))


def test_api_does_not_import_chronicle() -> None:
    violations = find_violations(API_SRC, frozenset())

    assert not violations, "\n".join(map(str, violations))


@pytest.mark.parametrize("distribution", ["magistrate", "magistrate-contracts"])
def test_core_and_contracts_declare_no_database_or_server(distribution: str) -> None:
    extra = declared_dependencies(distribution) & CORE_FORBIDDEN_DEPENDENCIES

    assert not extra, f"{distribution} declares dependencies that belong to the API: {extra}"


def test_the_api_depends_on_the_core_and_the_contracts() -> None:
    declared = declared_dependencies("magistrate-api")

    assert {"magistrate", "magistrate-contracts", "sqlalchemy", "fastapi"} <= declared


def disallowed_dependencies(declared: set[str], allowed: frozenset[str]) -> set[str]:
    return declared - allowed


def test_core_does_not_import_the_example_plugin() -> None:
    violations = find_violations(CORE_SRC, frozenset({"example_metrics"}))

    assert not violations, "\n".join(map(str, violations))


def test_core_validates_json_schema_at_runtime() -> None:
    assert "jsonschema" in declared_dependencies("magistrate")
    assert "jsonschema" not in declared_dependencies("magistrate-contracts")


def test_contracts_only_declare_allowed_dependencies() -> None:
    extra = disallowed_dependencies(
        declared_dependencies("magistrate-contracts"), CONTRACTS_ALLOWED_DEPENDENCIES
    )

    assert not extra, f"magistrate-contracts declares dependencies outside the allow-list: {extra}"


def test_contracts_declare_pydantic() -> None:
    assert "pydantic" in declared_dependencies("magistrate-contracts")


@pytest.mark.parametrize(
    ("declared", "expected"),
    [({"pydantic"}, set()), ({"pydantic", "numpy"}, {"numpy"}), ({"pyyaml"}, {"pyyaml"})],
)
def test_allow_list_accepts_only_pydantic(declared: set[str], expected: set[str]) -> None:
    assert disallowed_dependencies(declared, CONTRACTS_ALLOWED_DEPENDENCIES) == expected


@pytest.mark.parametrize("distribution", ["magistrate", "magistrate-contracts", "magistrate-api"])
def test_no_distribution_depends_on_chronicle(distribution: str) -> None:
    chronicle = {name for name in declared_dependencies(distribution) if is_chronicle(name)}

    assert not chronicle, f"{distribution} depends on Chronicle: {chronicle}"


# ------------------------------------------------------------------ the checker itself


def _write(src: Path, relative: str, content: str) -> None:
    path = src / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_checker_flags_forbidden_import_with_file_and_line(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/models.py", '"""Doc."""\n\nfrom magistrate.cli import app\n')

    violations = find_violations(tmp_path, CONTRACTS_FORBIDDEN, root=tmp_path)

    assert [str(v) for v in violations] == [
        f"{Path('pkg', 'models.py')}:3: forbidden import `magistrate.cli`"
    ]


def test_checker_does_not_confuse_contracts_with_core(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/a.py", "import magistrate_contracts\n")

    assert find_violations(tmp_path, CONTRACTS_FORBIDDEN, root=tmp_path) == []


def test_checker_ignores_relative_imports(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/a.py", "from . import magistrate\nfrom .chronicle import x\n")

    assert find_violations(tmp_path, CONTRACTS_FORBIDDEN, root=tmp_path) == []


@pytest.mark.parametrize(
    "source",
    [
        "import chronicle\n",
        "import chronicle_contracts.events as events\n",
        "from chronicle_eventstore import Store\n",
        "def f() -> None:\n    import chronicle\n",
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    import chronicle_contracts\n",
    ],
)
def test_checker_flags_chronicle_everywhere(tmp_path: Path, source: str) -> None:
    _write(tmp_path, "pkg/a.py", source)

    violations = find_violations(tmp_path, frozenset(), root=tmp_path)

    assert len(violations) == 1
    assert violations[0].module.startswith("chronicle")


def test_checker_flags_an_api_import_from_the_core(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/a.py", "from magistrate_api.db import engine\n")

    violations = find_violations(tmp_path, frozenset({"magistrate_api"}), root=tmp_path)

    assert [v.module for v in violations] == ["magistrate_api.db"]

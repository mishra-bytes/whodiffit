"""The import rules in docs/ARCHITECTURE.md section 5."""

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[1] / "whodiffit"
AGENT_MAY_IMPORT = {"agent", "limits", "redact", "db"}


def imported_names(file: Path, package: list[str]) -> set[str]:
    """Full names of everything a file imports. `package` is the package the file is in."""
    names = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            start = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join([*start, *filter(None, [node.module])])
            names.update(f"{module}.{alias.name}" for alias in node.names)
    return names


def broken_rules(source: Path) -> list[str]:
    problems = []
    for file in sorted(source.rglob("*.py")):
        path = file.relative_to(source)
        area = path.parts[0]
        for name in sorted(imported_names(file, ["whodiffit", *path.parts[:-1]])):
            top, _, rest = name.partition(".")
            part = rest.partition(".")[0]
            if top in ("practice_api", "evaluation"):
                problems.append(f"{path} imports {name}")
            elif top != "whodiffit":
                continue
            elif area == "runner" and part in ("agent", "", "*"):
                problems.append(f"{path} imports {name}")
            elif (
                area == "agent"
                and path.parts != ("agent", "tools.py")
                and part not in AGENT_MAY_IMPORT
            ):
                problems.append(f"{path} imports {name}")
    return problems


def test_whodiffit_follows_the_import_rules():
    assert list(SOURCE.rglob("*.py")), "no source files were found"
    assert broken_rules(SOURCE) == []


@pytest.mark.parametrize(
    ("file", "line"),
    [
        ("runner/search.py", "import whodiffit.agent.loop"),
        ("runner/search.py", "from whodiffit.agent import loop"),
        ("runner/search.py", "from whodiffit import agent"),
        ("runner/search.py", "from ..agent.loop import run"),
        ("runner/search.py", "from .. import agent"),
        ("runner/search.py", "import whodiffit"),
        ("runner/search.py", "def later():\n    from whodiffit import agent"),
        ("agent/loop.py", "from whodiffit.runner import proof"),
        ("agent/loop.py", "from ..runner.proof import label"),
        ("agent/loop.py", "from whodiffit import report"),
        ("agent/tools.py", "import evaluation.answers"),
        ("report.py", "from practice_api import server"),
        ("cli.py", "import evaluation"),
    ],
)
def test_a_broken_rule_is_found(tmp_path, file, line):
    target = tmp_path / file
    target.parent.mkdir(exist_ok=True)
    target.write_text(line)
    assert len(broken_rules(tmp_path)) == 1


@pytest.mark.parametrize(
    ("file", "line"),
    [
        ("agent/loop.py", "from whodiffit import limits, redact, db"),
        ("agent/loop.py", "from .tools import run_test\nfrom ..limits import reserve"),
        ("agent/tools.py", "from whodiffit.runner.runner import run_test"),
        ("runner/runner.py", "from . import guard\nfrom whodiffit.db import save\nimport json"),
        ("cli.py", "from whodiffit.agent import loop\nfrom .runner import runner"),
    ],
)
def test_an_allowed_import_is_accepted(tmp_path, file, line):
    target = tmp_path / file
    target.parent.mkdir(exist_ok=True)
    target.write_text(line)
    assert broken_rules(tmp_path) == []

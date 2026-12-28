"""Every required test is in `required_tests.toml`, and it exists once that part is done.

A test names what it covers with a marker: `@pytest.mark.covers("SE-14", "Rule 3")`.
This check shows only that a test exists. A person still has to judge whether it is a good one.
"""

import ast
import re
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
REQUIRED = tomllib.loads((ROOT / "tests/required_tests.toml").read_text("utf-8"))["part"]
TABLES = {
    "TE": ("TEST_ENGINE.md", "## 11."),
    "IN": ("INVESTIGATOR.md", "## 10."),
    "SE": ("SECURITY.md", "## 11."),
}


def section(text: str, heading: str) -> str:
    """The text from a `## ` heading to the next one."""
    start = text.index(f"\n{heading}") + 1
    end = text.find("\n## ", start)
    return text[start:] if end == -1 else text[start:end]


def count_situations(text: str) -> int:
    """Rows of a table, without its header and without group headings such as `| **Cost** | |`."""
    rows = [line for line in text.splitlines() if line.startswith("|")]
    situations = [r for r in rows if not re.fullmatch(r"\| \*\*[^|]*\*\* \| *\|", r)]
    return len(situations) - 2


def required_ids(docs: Path) -> set[str]:
    ids = set()
    for prefix, (file, heading) in TABLES.items():
        rows = count_situations(section((docs / file).read_text(), heading))
        ids.update(f"{prefix}-{number:02d}" for number in range(1, rows + 1))
    ids.update(re.findall(r"^\| `(CF-\d\d)` \|", (docs / "TESTING.md").read_text(), re.MULTILINE))
    rules = section((docs / "ARCHITECTURE.md").read_text(), "## 2.")
    ids.update(f"Rule {number}" for number in re.findall(r"^(\d+)\. ", rules, re.MULTILINE))
    return ids


def covered_ids(tests: Path) -> set[str]:
    """IDs named in `@pytest.mark.covers(...)`, read from the files without running them."""
    ids = set()
    for file in tests.rglob("test_*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
                "test"
            ):
                for mark in node.decorator_list:
                    if isinstance(mark, ast.Call) and ast.unparse(mark.func).endswith(
                        "mark.covers"
                    ):
                        ids.update(ast.literal_eval(argument) for argument in mark.args)
    return ids


def missing_tests(parts: list[dict], covered: set[str]) -> dict[str, list[str]]:
    missing = {
        part["name"]: [i for i in part["tests"] if i not in covered]
        for part in parts
        if part["done"]
    }
    return {name: ids for name, ids in missing.items() if ids}


def test_every_required_id_belongs_to_exactly_one_part():
    planned = Counter(i for part in REQUIRED for i in part["tests"])
    assert set(planned) == required_ids(DOCS)
    assert [i for i, times in planned.items() if times > 1] == []


def test_the_documents_ask_for_the_number_of_tests_that_was_reviewed():
    kinds = Counter(re.split("[- ]", i)[0] for i in required_ids(DOCS))
    assert kinds == {"TE": 21, "IN": 29, "SE": 57, "CF": 7, "Rule": 12}


def test_every_id_of_a_finished_part_has_a_test():
    assert missing_tests(REQUIRED, covered_ids(ROOT / "tests")) == {}


def test_no_test_names_an_id_that_does_not_exist():
    assert covered_ids(ROOT / "tests") - required_ids(DOCS) == set()


def test_a_finished_part_stays_finished():
    """So that nobody can switch a check off by calling its part open again."""
    done = [part["name"] for part in REQUIRED if part["done"]]
    assert done[:11] == [
        "Hiding secrets",
        "Database, lock and limits",
        "Loading and comparing setups",
        "Sending requests safely",
        "Changing, undoing and blocking",
        "Proving one cause",
        "Search without AI",
        "Report and command line",
        "Reading logs and documents",
        "The agent's five tools",
        "The agent's loop",
    ]


PARTS = [
    {"name": "Setup", "done": True, "tests": []},
    {"name": "Sending", "done": True, "tests": ["Rule 2", "Rule 8", "SE-01", "SE-02", "TE-17"]},
    {"name": "Later", "done": False, "tests": ["SE-04"]},
]


def test_a_missing_test_of_a_finished_part_is_found():
    assert missing_tests(PARTS, {"Rule 2", "SE-01", "TE-17"}) == {"Sending": ["Rule 8", "SE-02"]}


def test_an_unfinished_part_needs_no_tests_yet():
    assert missing_tests(PARTS, {"Rule 2", "Rule 8", "SE-01", "SE-02", "TE-17"}) == {}


def test_only_the_marker_on_a_test_counts(tmp_path):
    (tmp_path / "test_x.py").write_text(
        "import pytest\n\n"
        '@pytest.mark.covers("SE-01", "Rule 3")\ndef test_a(): ...\n\n'
        '@pytest.mark.covers("SE-02")\ndef helper(): ...\n\n'
        '# @pytest.mark.covers("SE-03")\ndef test_b(): "SE-04"\n'
    )
    assert covered_ids(tmp_path) == {"SE-01", "Rule 3"}

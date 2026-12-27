"""Every ID that a test names is in the documents, and a finished step has all its tests.

A test names what it covers with a marker: `@pytest.mark.covers("SE-14", "Rule 3")`.
This check shows only that a test exists. A person still has to judge whether it is a good one.
"""

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
TABLES = {
    "TE": ("TEST_ENGINE.md", "## 11."),
    "IN": ("INVESTIGATOR.md", "## 10."),
    "SE": ("SECURITY.md", "## 11."),
}
NOT_IN_A_TABLE_YET = {"CF-05", "CF-06", "CF-07"}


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
    ids = set(NOT_IN_A_TABLE_YET)
    for prefix, (file, heading) in TABLES.items():
        rows = count_situations(section((docs / file).read_text(), heading))
        ids.update(f"{prefix}-{number:02d}" for number in range(1, rows + 1))
    ids.update(re.findall(r"^\| `(CF-\d\d)` \|", (docs / "TESTING.md").read_text(), re.MULTILINE))
    rules = section((docs / "ARCHITECTURE.md").read_text(), "## 2.")
    ids.update(f"Rule {number}" for number in re.findall(r"^(\d+)\. ", rules, re.MULTILINE))
    return ids


def ids_in_line(line: str) -> list[str]:
    """`TE-01` to `TE-03` means all three. "Rules 2 and 8" means two rules."""
    found = []
    for prefix, first, last in re.findall(r"`([A-Z]{2})-(\d\d)`(?: to `[A-Z]{2}-(\d\d)`)?", line):
        numbers = range(int(first), int(last or first) + 1)
        found.extend(f"{prefix}-{number:02d}" for number in numbers)
    for rules in re.findall(r"Rules? (\d+(?:(?:, | and )\d+)*)", line):
        found.extend(f"Rule {number}" for number in re.findall(r"\d+", rules))
    return found


def ids_by_step(plan: str) -> dict[str, list[str]]:
    steps = {}
    for block in re.split(r"^### Step ", plan, flags=re.MULTILINE)[1:]:
        block = block.split("\n## ")[0]
        line = re.search(r"^\*\*Tests:\*\*(.*)$", block, re.MULTILINE)
        steps[block.split(".")[0]] = ids_in_line(line[1]) if line else []
    return steps


def done_steps(plan: str) -> set[str]:
    return set(re.findall(r"^\| (\w+) \|.*\| Done[^|]*\|$", plan, re.MULTILINE))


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


def missing_tests(plan: str, covered: set[str]) -> dict[str, list[str]]:
    done = done_steps(plan)
    missing = {
        step: [i for i in ids if i not in covered]
        for step, ids in ids_by_step(plan).items()
        if step in done
    }
    return {step: ids for step, ids in missing.items() if ids}


def test_the_documents_ask_for_the_number_of_tests_that_was_reviewed():
    kinds = Counter(re.split("[- ]", i)[0] for i in required_ids(DOCS))
    assert kinds == {"TE": 21, "IN": 29, "SE": 57, "CF": 7, "Rule": 12}


def test_no_test_names_an_id_that_does_not_exist():
    assert covered_ids(ROOT / "tests") - required_ids(DOCS) == set()


PLAN = """
| 1 | Setup | | Done |
| 2 | Sending | | Done |
| 3 | Later | | Open |

### Step 1. Setup
### Step 2. Sending

**Tests:** Rules 2 and 8, `SE-01` to `SE-03`, `TE-17`

### Step 3. Later

**Tests:** `SE-04`
"""


def test_a_missing_test_of_a_finished_step_is_found():
    covered = {"Rule 2", "SE-01", "SE-03", "TE-17"}
    assert missing_tests(PLAN, covered) == {"2": ["SE-02", "Rule 8"]}


def test_an_unfinished_step_needs_no_tests_yet():
    covered = {"Rule 2", "Rule 8", "SE-01", "SE-02", "SE-03", "TE-17"}
    assert missing_tests(PLAN, covered) == {}


def test_only_the_marker_on_a_test_counts(tmp_path):
    (tmp_path / "test_x.py").write_text(
        "import pytest\n\n"
        '@pytest.mark.covers("SE-01", "Rule 3")\ndef test_a(): ...\n\n'
        '@pytest.mark.covers("SE-02")\ndef helper(): ...\n\n'
        '# @pytest.mark.covers("SE-03")\ndef test_b(): "SE-04"\n'
    )
    assert covered_ids(tmp_path) == {"SE-01", "Rule 3"}

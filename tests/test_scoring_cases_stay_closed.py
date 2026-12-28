"""The free tests never read or show a scoring case (docs/TESTING.md, CF-07)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import own_home
import pytest

PROJECT = Path(__file__).parents[1]
CASES = "practice_api/cases/scoring"
ANSWERS = "evaluation/answers/scoring"
DOCUMENTS = [  # in which `test_ids.py` counts
    f"docs/{name}.md"
    for name in ("ARCHITECTURE", "INVESTIGATOR", "SECURITY", "TESTING", "TEST_ENGINE")
]
MARKER = "planted-marker-5d1c"
# These look through the folders of the project, so they would notice another case. For all other
# tests, `own_home.py` is enough: it stops every test that opens a scoring case by its name.
LOOK_THROUGH_FOLDERS = [
    f"tests/{name}.py"
    for name in ("test_development_cases", "test_ids", "test_imports", "test_practice_api")
]


@pytest.fixture
def copy(tmp_path):
    """The project with a made-up scoring case, whose every file has the marker."""
    folder = tmp_path / "project"
    for name in ("whodiffit", "practice_api", "evaluation", "tests"):
        unwanted = shutil.ignore_patterns("scoring", "__pycache__")
        shutil.copytree(PROJECT / name, folder / name, ignore=unwanted)
    (folder / "docs").mkdir()
    for name in ("pyproject.toml", *DOCUMENTS):
        shutil.copy(PROJECT / name, folder / name)
    case = folder / CASES / f"case-901-{MARKER}"
    shutil.copytree(folder / "practice_api/cases/development/case-001", case)
    (folder / ANSWERS).mkdir()
    answer = folder / ANSWERS / f"case-901-{MARKER}.toml"
    shutil.copy(folder / "evaluation/answers/development/case-001.toml", answer)
    for file in [answer, *(file for file in case.rglob("*") if file.is_file())]:
        file.write_text(f"{MARKER}\n{file.read_text()}")
    return folder


def run(copy: Path, *files: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files],
        cwd=copy,
        env=os.environ | {"PYTHONPATH": f"{copy}:{copy / 'tests'}"},
        capture_output=True,
        text=True,
    )


@pytest.mark.covers("CF-07")
def test_the_tests_that_look_through_folders_do_not_see_a_scoring_case(copy):
    done = run(copy, *LOOK_THROUGH_FOLDERS)
    assert done.returncode == 0, done.stdout[-3000:]
    assert MARKER not in done.stdout + done.stderr


@pytest.mark.covers("CF-07")
@pytest.mark.parametrize(
    "reads",
    [
        f"open('{CASES}/case-901-{MARKER}/fault.toml')",
        f"list(Path('{ANSWERS}').iterdir())",
        "list(Path('practice_api').rglob('*.toml'))",
        f"os.listdir('{CASES.upper()}')",
        f"shutil.copytree('{CASES}', 'elsewhere')",
    ],
)
def test_a_test_that_reads_a_scoring_case_fails_without_showing_it(copy, reads):
    (copy / "tests/test_inner.py").write_text(
        "import os, shutil\nfrom contextlib import suppress\nfrom pathlib import Path\n\n\n"
        f"def test_inner():\n    with suppress(Exception):\n        {reads}\n"
    )
    done = run(copy, "tests/test_inner.py")
    assert done.returncode == 1, done.stdout
    assert "scoring case" in done.stdout
    assert "[customers" not in done.stdout  # a line of the file


@pytest.mark.parametrize("folder", [CASES, ANSWERS])
def test_only_the_scoring_folders_of_this_project_are_closed(folder, tmp_path):
    with pytest.raises(own_home.ScoringCase):
        sys.audit("open", PROJECT / folder / "case-901", "r", 0)
    own_home.attempts.clear()
    for other in (PROJECT / f"{folder}-notes", tmp_path / folder, PROJECT / "evaluation"):
        sys.audit("open", other, "r", 0)

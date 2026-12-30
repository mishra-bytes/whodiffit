"""No test, and no script that uses the test helpers, may touch the real `~/.whodiffit/`."""

import os
import subprocess
import sys
from pathlib import Path

import own_home
import pytest

from whodiffit.db import open_database

HERE = Path(__file__).parent
HELPERS = [file for file in HERE.rglob("*.py") if not file.name.startswith("test_")]


@pytest.fixture
def real_home(monkeypatch, tmp_path):
    """An empty folder that stands in for the real home, so a broken check does no harm."""
    monkeypatch.setattr(own_home, "real_home", os.path.realpath(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    yield Path(os.path.realpath(tmp_path))
    assert own_home.attempts
    own_home.attempts.clear()


def test_the_program_cannot_save_in_the_real_home(real_home):
    with pytest.raises(own_home.RealHomeFolder), open_database():
        pass
    assert not list(real_home.iterdir())


@pytest.mark.parametrize("event", ["open", "sqlite3.connect", "os.mkdir", "os.remove"])
def test_nothing_in_the_folder_can_be_used(real_home, event):
    with pytest.raises(own_home.RealHomeFolder):
        sys.audit(event, real_home / ".whodiffit" / "whodiffit.db")
    with pytest.raises(own_home.RealHomeFolder):
        sys.audit(event, real_home / ".WhoDiffIt" / "whodiffit.db")  # the same folder on macOS
    sys.audit(event, real_home / ".whodiffit-of-another-program")


def test_the_database_cannot_be_opened_directly(real_home):
    folder = real_home / ".whodiffit"
    for address in (f"{(folder / 'whodiffit.db').as_uri()}?mode=rw", f"file:{folder}/whodiffit.db"):
        with pytest.raises(own_home.RealHomeFolder):
            sys.audit("sqlite3.connect", address)


@pytest.mark.parametrize("environment", [None, {}], ids=["the same", "no home"])
def test_a_program_cannot_be_started_with_the_real_home(real_home, environment):
    with pytest.raises(own_home.RealHomeFolder):
        subprocess.run([sys.executable, "-c", ""], env=environment)
    given = os.environ if environment is None else environment
    with pytest.raises(own_home.RealHomeFolder):
        os.posix_spawn(sys.executable, [sys.executable, "-c", ""], given)
    with pytest.raises(own_home.RealHomeFolder):
        os.execve(sys.executable, [sys.executable, "-c", "print('started')"], given)


def test_a_command_line_cannot_be_started_with_the_real_home(real_home):
    with pytest.raises(own_home.RealHomeFolder):
        os.system("true")


def test_an_attempt_fails_the_test_even_if_the_error_is_hidden(tmp_path):
    (tmp_path / "conftest.py").write_text((HERE / "conftest.py").read_text())
    (tmp_path / "test_inner.py").write_text(
        "import subprocess\n\n\ndef test_inner():\n"
        "    try:\n        subprocess.run(['true'], env={})\n    except Exception:\n        pass\n"
    )
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path)],
        cwd=tmp_path,
        env=os.environ | {"PYTHONPATH": str(HERE)},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 1, done.stdout
    assert "tried to use the real home folder" in done.stdout


@pytest.mark.parametrize("helper", HELPERS, ids=lambda file: f"{file.parent.name}-{file.stem}")
def test_a_script_that_uses_a_helper_gets_a_temporary_home(helper):
    """Without pytest, only the import protects the user's saved cases."""
    code = (
        "import os, runpy\n"
        "del os.environ['HOME']\n"
        f"runpy.run_path({str(helper)!r}, run_name='imported')\n"
        "from pathlib import Path\n"
        "print(Path.home())"
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=HERE.parent,
        env=os.environ | {"PYTHONPATH": f"{HERE.parent}:{HERE}"},
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    home = done.stdout.strip()
    assert "whodiffit-home-" in home
    assert not Path(home).exists()  # removed at the end

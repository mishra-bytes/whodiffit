"""Keeps the real `~/.whodiffit/` out of every test, and out of every script that uses these files.
It does the same for the scoring cases, which nobody may read before the scoring run.

Importing it is enough. `conftest.py` and every file with test helpers do that.
"""

import atexit
import os
import pwd
import shutil
import sys
import tempfile
from urllib.parse import unquote, urlsplit

# Not from HOME, which can already be a temporary folder.
real_home = os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
project = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

attempts: list[str] = []
# Which argument of the event has the environment of the new program. Without one, it gets ours.
STARTS_A_PROGRAM = {"subprocess.Popen": 3, "os.posix_spawn": 2, "os.exec": 2, "os.system": None}


class RealHomeFolder(Exception):
    """A test or a script tried to use the saved cases of the user."""


class ScoringCase(Exception):
    """A test or a script tried to read a scoring case."""


def is_real_home(folder: str | None) -> bool:
    return not folder or os.path.realpath(folder) == real_home  # without HOME, it is looked up


def is_in(path: object, *folders: str) -> bool:
    if not isinstance(path, str | bytes | os.PathLike):
        return False  # such as the number of an open file
    name = os.fsdecode(path)
    if name.startswith("file:"):  # how SQLite is told to open a file
        name = unquote(urlsplit(name).path)
    # In small letters, because macOS takes `.WhoDiffIt` for the same folder.
    name = f"{os.path.abspath(name)}/".lower()
    return any(name.startswith(f"{folder}/".lower()) for folder in folders)


def is_saved_data(path: object) -> bool:
    return is_in(path, os.path.join(real_home, ".whodiffit"))


def is_scoring_case(path: object) -> bool:
    return is_in(
        path,
        os.path.join(project, "practice_api", "cases", "scoring"),
        os.path.join(project, "evaluation", "answers", "scoring"),
    )


# shortcut: it cannot see what another program opens, so that one is judged by its HOME
def block_the_real_home(event: str, args: tuple) -> None:
    if event in STARTS_A_PROGRAM:
        place = STARTS_A_PROGRAM[event]
        environment = os.environ if place is None or args[place] is None else args[place]
        blocked = is_real_home(environment.get("HOME"))
    elif event in ("open", "sqlite3.connect") or event.startswith("os."):
        if any(map(is_scoring_case, args)):
            attempts.append(event)
            raise ScoringCase(f"{event} would read a scoring case. No test may do that.")
        blocked = any(is_saved_data(arg) for arg in args)
    else:
        return
    if blocked:
        attempts.append(event)
        raise RealHomeFolder(f"{event} would use the real home folder. Use a temporary one.")


if is_real_home(os.environ.get("HOME")):
    os.environ["HOME"] = tempfile.mkdtemp(prefix="whodiffit-home-")
    atexit.register(shutil.rmtree, os.environ["HOME"], ignore_errors=True)

sys.addaudithook(block_the_real_home)

"""Keeps the real `~/.whodiffit/` out of every test, and out of every script that uses these files.

Importing it is enough. `conftest.py` and every file with test helpers do that.
"""

import atexit
import os
import pwd
import shutil
import sys
import tempfile

# Not from HOME, which can already be a temporary folder.
real_home = os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)

attempts: list[str] = []


class RealHomeFolder(Exception):
    """A test or a script tried to use the saved cases of the user."""


def is_real_home(folder: str | None) -> bool:
    return not folder or os.path.realpath(folder) == real_home  # without HOME, it is looked up


def is_saved_data(path: object) -> bool:
    if not isinstance(path, str | bytes | os.PathLike):
        return False  # such as the number of an open file
    folder = os.path.join(real_home, ".whodiffit")
    return f"{os.path.abspath(os.fsdecode(path))}/".startswith(f"{folder}/")


# shortcut: it cannot see what another program opens, so that one is judged by its HOME
def block_the_real_home(event: str, args: tuple) -> None:
    if event == "subprocess.Popen":
        environment = os.environ if args[3] is None else args[3]
        blocked = is_real_home(environment.get("HOME"))
    elif event in ("open", "sqlite3.connect") or event.startswith("os."):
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

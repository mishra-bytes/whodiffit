"""Runs a command as a person at a terminal does."""

import os
import pty
import select
import subprocess
from pathlib import Path

import own_home  # noqa: F401  (gives a script a temporary home folder)

ROOT = Path(__file__).parents[1]


def at_a_terminal(command: list, typed: list[tuple[str, str]], **environment: str) -> str:
    """A real terminal, with a person who types each text once they see the words before it."""
    person, terminal = pty.openpty()
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        env=os.environ | environment,
        stdin=terminal,
        stdout=terminal,
        stderr=terminal,
        start_new_session=True,  # otherwise a hidden question goes to the terminal of the tests
    )
    os.close(terminal)
    seen, answered = "", 0
    waiting = list(typed)
    while select.select([person], [], [], 20)[0]:
        try:
            part = os.read(person, 65536)
        except OSError:  # Linux says so when the program has ended
            break
        if not part:
            break
        seen += part.decode("utf-8", "replace")
        while waiting and waiting[0][0] in seen[answered:]:
            words, text = waiting.pop(0)
            answered = seen.index(words, answered) + len(words)
            os.write(person, text.encode())
    os.close(person)
    process.wait(20)
    return seen.replace("\r\n", "\n")

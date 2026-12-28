"""Runs the program's real code in a separate process, and stops it by force at a chosen moment.

The program does not know about this. The moment is just before or just after one call of one of its
functions. There the process waits, and is then stopped with SIGKILL, so it cannot clean up.
"""

import importlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from typing import Any, Literal

import own_home  # noqa: F401  (gives a script a temporary home folder)

ROOT = Path(__file__).parents[1]
LONGEST = 60  # seconds
MARK = "the chosen moment was reached"


def stop_by_force(
    program: str,
    function: str,  # such as `whodiffit.limits:Limits.reserve_request`
    when: Literal["before", "after"],
    call: int = 1,  # 1 is the first call of the function
) -> str:
    """Run Python code until the moment, and stop it. Returns what it printed until then."""
    process = start(program, function, when, call)
    printed = []
    with stopped_at_the_end(process):
        for line in process.stdout:
            if line.strip() == MARK:
                break
            printed.append(line)
        else:
            raise AssertionError(f"The program ended before {function} was called {call} times.")
    return "".join(printed)


def stop_by_force_when(program: str, has_happened: Callable[[], bool]) -> None:
    """Run Python code until something outside it happened, such as that a request arrived."""
    process = start(program)
    with stopped_at_the_end(process):
        while not has_happened():
            assert process.poll() is None, "The program ended before it happened."
            time.sleep(0.01)


def start(program: str, *moment: str | int) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, __file__, json.dumps([program, *moment])],
        cwd=ROOT,
        env=os.environ | {"PYTHONPATH": f"{ROOT}:{ROOT / 'tests'}"},
        stdin=subprocess.PIPE,  # never a terminal
        stdout=subprocess.PIPE,
        text=True,
    )


@contextmanager
def stopped_at_the_end(process: subprocess.Popen) -> Iterator[None]:
    too_long = Timer(LONGEST, process.kill)  # so that a program that hangs cannot stop all tests
    too_long.start()
    try:
        yield
    finally:
        too_long.cancel()
        process.kill()
        process.communicate()
    assert process.returncode == -signal.SIGKILL


def wait_at(function: str, when: str, call: int) -> None:
    module, _, path = function.partition(":")
    *owners, name = path.split(".")
    owner: Any = importlib.import_module(module)
    for each in owners:
        owner = getattr(owner, each)
    real: Callable = getattr(owner, name)
    calls = 0

    def wait() -> None:
        print(MARK, flush=True)
        signal.pause()

    def watched(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        is_the_moment = calls == call
        if is_the_moment and when == "before":
            wait()
        try:
            return real(*args, **kwargs)
        finally:
            if is_the_moment and when == "after":
                wait()

    setattr(owner, name, watched)


if __name__ == "__main__":
    program, *moment = json.loads(sys.argv[1])
    if moment:
        wait_at(*moment)
    exec(compile(program, "<program>", "exec"), {"__name__": "__main__"})

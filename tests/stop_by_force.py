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
from collections.abc import Callable
from pathlib import Path
from threading import Timer
from typing import Any, Literal

ROOT = Path(__file__).parents[1]
LONGEST = 60  # seconds
MARK = "the chosen moment was reached"


def stop_by_force(
    program: str,
    function: str,  # such as `whodiffit.limits:Limits.reserve_request`
    when: Literal["before", "after"],
    call: int = 1,  # 1 is the first call of the function
    environment: dict[str, str] | None = None,
) -> str:
    """Run Python code until the moment, and stop it. Returns what it printed until then."""
    process = subprocess.Popen(
        [sys.executable, __file__, json.dumps([program, function, when, call])],
        cwd=ROOT,
        env=os.environ | {"PYTHONPATH": f"{ROOT}:{ROOT / 'tests'}"} | (environment or {}),
        stdin=subprocess.PIPE,  # never a terminal
        stdout=subprocess.PIPE,
        text=True,
    )
    too_long = Timer(LONGEST, process.kill)  # so that a program that hangs cannot stop all tests
    too_long.start()
    printed = []
    try:
        for line in process.stdout:
            if line.strip() == MARK:
                break
            printed.append(line)
        else:
            raise AssertionError(f"The program ended before {function} was called {call} times.")
    finally:
        too_long.cancel()
        process.kill()
        process.communicate()
    assert process.returncode == -signal.SIGKILL
    return "".join(printed)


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
    program, function, when, call = json.loads(sys.argv[1])
    wait_at(function, when, call)
    exec(compile(program, "<program>", "exec"), {"__name__": "__main__"})

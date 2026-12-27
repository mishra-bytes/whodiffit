"""Starts the practice API as a separate program and keeps hold of it."""

import json
import subprocess
import sys
from pathlib import Path

from pydantic import JsonValue


class PracticeApi:
    """Use it in a `with` block. The practice API stops at the end of the block."""

    def __init__(self, fault_file: Path, log_file: Path):
        self.log_file = log_file
        self.process = subprocess.Popen(
            [sys.executable, "-m", "practice_api", fault_file.resolve(), log_file.resolve()],
            cwd=Path(__file__).parents[1],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        port = self.process.stdout.readline().strip()
        if not port:
            self.stop()
            raise RuntimeError(f"The practice API did not start with {fault_file}.")
        self.address = f"http://127.0.0.1:{port}"

    def change_setting(self, customer: str, setting: str, value: JsonValue) -> None:
        """Make a change in the user's place, through the control pipe."""
        order = {"customer": customer, "setting": setting, "value": value}
        self.process.stdin.write(json.dumps(order) + "\n")
        self.process.stdin.flush()
        reply = self.process.stdout.readline()
        if not reply or not json.loads(reply)["done"]:
            raise RuntimeError(f"The practice API could not change {setting} of {customer}.")

    def requests(self) -> list[dict]:
        """Every request it received, in order."""
        return [json.loads(line) for line in self.log_file.read_text("utf-8").splitlines()]

    def stop(self) -> None:
        try:
            self.process.communicate(timeout=10)  # closes the pipe, which stops the program
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.communicate()

    def __enter__(self) -> PracticeApi:
        return self

    def __exit__(self, *_) -> None:
        self.stop()

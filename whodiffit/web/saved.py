"""The saved rows of one case, read once for the whole page (docs/DESIGN.md)."""

import json
import time
from collections.abc import Iterable
from typing import Any

from whodiffit.case import Role
from whodiffit.db import Database
from whodiffit.runner.changes import leftovers
from whodiffit.runner.proof import HOPED
from whodiffit.web.state import failure_words, rules_of, status_of, status_words, waits_for
from whodiffit.web.words import Piece, Setting, settings_of

type Pieces = list[Piece]

SETUP: dict[str, str] = {"working": "Working setup", "failing": "Failing setup"}
OTHER: dict[str, Role] = {"working": "failing", "failing": "working"}
BY_AI: Pieces = [("text", " "), ("muted", "(AI)")]
STATE = {
    "Verified": "ok",
    "Testing": "live",
    "Needs you": "bad",
    "Unconfirmed": "warn",
    "Ruled out": "out",
    "Not testable": "none",
    "Not tested": "none",
}


def clock(seconds: int) -> str:
    """Such as `1:05`. `app.js` writes it in the same way."""
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


def count(number: int, word: str) -> str:
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


class Saved:
    """The saved rows of one case, read once."""

    def __init__(self, database: Database, case: dict[str, Any], content: dict[str, Any]):
        self.database, self.case, self.content = database, case, content
        self.id: int = case["id"]
        self.rules = rules_of(case)
        self.is_live = case["state"] == "running"
        differences = content["differences"]
        shown = settings_of([(d["path"], d["working"], d["failing"]) for d in differences])
        rows = database.select("differences", case_id=self.id)
        self.number_of = {row["id"]: number for number, row in enumerate(rows, start=1)}
        self.settings = {d["number"]: each for d, each in zip(differences, shown, strict=True)}
        self.tests: list[dict[str, Any]] = content["tests"]
        rows = database.select("tests", case_id=self.id)
        self.finished_at = {row["id"]: row["finished_at"] for row in rows}
        self.sent: dict[int, list[dict[str, Any]]] = {}
        for request in database.select("requests", case_id=self.id):
            self.sent.setdefault(request["test_id"], []).append(request)
        times = [row["sent_at"] for each in self.sent.values() for row in each if row["sent_at"]]
        self.began = min(times, default=None)
        self.waiting = waits_for(database, case, self.rules, rows) if self.is_live else None
        self.running = next((t for t in self.tests if t["state"] == "running"), None)
        self.status, self.cause = status_of(database, case, self.rules)
        self.left = [] if self.is_live else leftovers(database, self.id)

    def of(self, numbers: Iterable[int]) -> list[Setting]:
        return [self.settings[number] for number in numbers]

    def label(self, cause: dict[str, Any]) -> str | None:
        """The saved label, or what happens to the cause right now."""
        if cause["label"] is None and self.running and self.running["cause"] == cause["id"]:
            return "Needs you" if self.waiting else "Testing"
        return cause["label"]

    def tests_of(self, cause: dict[str, Any]) -> list[dict[str, Any]]:
        return [test for test in self.tests if test["cause"] == cause["id"]]

    def seconds(self) -> int:
        """Since the first request, because the time limit begins there."""
        until = time.time() if self.is_live else self.case["finished_at"]
        return max(0, int(until - self.began)) if self.began and until else 0

    def time_of(self, test: dict[str, Any]) -> str:
        """When this test finished, counted from the first request."""
        at = self.finished_at[test["id"]]
        return clock(max(0, int(at - self.began))) if at and self.began else ""

    def verified(self) -> list[dict[str, Any]]:
        """The Verified causes, the smallest first."""
        found = [each for each in self.content["causes"] if each["label"] == "Verified"]
        return sorted(found, key=lambda cause: (len(cause["differences"]), cause["id"]))

    def one_way(self, cause: dict[str, Any]) -> str | None:
        """The only direction that worked, if both were tested in full."""
        tested = {test["kind"] for test in self.tests_of(cause) if test["is_valid"]}
        is_one = len(cause["worked_in"]) == 1 and len(tested) == len(HOPED)
        return cause["worked_in"][0] if is_one else None


def reply_words(saved: Saved, request: dict[str, Any]) -> str:
    """Such as `200 OK`, or `403 permission_missing` for the failure that the case is about."""
    if request["response_json"] is None:
        return "no reply"
    if request["result"] == "target failure":
        return failure_words(saved.rules["failure"])
    return status_words(json.loads(request["response_json"].text)["status"])


def block(title: str, *lines: Pieces | str, by_ai: bool = False, command: str = "") -> dict:
    """A small heading with a few lines under it."""
    return {
        "title": [("text", title), *(BY_AI if by_ai else [])],
        "lines": [[("text", line)] if isinstance(line, str) else line for line in lines],
        "command": command,
    }

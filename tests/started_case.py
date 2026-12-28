"""Takes a made-up case through the real approvals, up to the moment a request can be sent."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from made_up_case import CASE, setups, write_case

from whodiffit.case import ROLES, load_case
from whodiffit.compare import compare_setups
from whodiffit.db import Database
from whodiffit.limits import Limits, LimitValues
from whodiffit.runner.guard import (
    Approvals,
    Planned,
    approve_targets,
    approve_test,
    open_access,
    plan_of,
)
from whodiffit.runner.http import Sender, Sent, look_up

TOKENS = {
    "CUSTOMER_A_TOKEN": "made-up-token-for-1001",
    "CUSTOMER_B_TOKEN": "made-up-token-for-1002",
}


class StartedCase:
    """`shown` holds every question exactly as the user would see it."""

    def __init__(
        self,
        folder: Path,
        database: Database,
        address: str,
        *,
        change: Callable[[str], str] = lambda text: text,  # edits the text of case.toml
        working: dict | None = None,
        failing: dict | None = None,
        answers: tuple[bool, ...] = (),  # yes to every question after these
        environment: Any = TOKENS,
        timeout: float = 5,
        lookup: Callable[[str, int], list[str]] = look_up,
    ):
        text = change(CASE.replace("http://127.0.0.1:8000", address))
        defaults = setups()
        write_case(folder, text, working or defaults[0], failing or defaults[1])
        self.shown: list[str] = []
        self._answers = list(answers)
        self.database = database
        self.case = load_case(folder)
        self.case_id = database.insert("cases", state="running", started_at=1.0)
        self.approvals = Approvals(database, self.case_id, self.answer)
        self.access = open_access(self.case, database, self.approvals, environment)
        self.differences = compare_setups(self.case)
        self.plans = {role: self.current_plan(role) for role in ROLES}
        approve_targets(self.plans, self.access, self.approvals)
        self.limits = Limits(database, self.case_id, LimitValues())
        self.sender = Sender(
            self.approvals,
            self.current_plan,
            self.access,
            database,
            self.limits,
            timeout,
            lookup=lookup,
        )

    def current_plan(self, role):
        return plan_of(self.case, self.differences, role)

    def answer(self, question: str) -> bool:
        self.shown.append(question)
        return self._answers.pop(0) if self._answers else True

    def send(self, role="working", template="tested", **options) -> Sent:
        chosen = {name: options.pop(name) for name in ("swapped", "value_of") if name in options}
        return self.sender.send(Planned(role, template, **chosen), purpose="test", **options)

    def approve_test(self, *requests: Planned, most_requests: int = 10) -> int:
        """A test that changes data in the failing setup. Returns its row."""
        setup = self.database.insert(
            "setups",
            case_id=self.case_id,
            role="failing",
            target=self.access.hider.hide("made-up target"),
            content_json=self.access.hider.hide("{}"),
        )
        test = self.database.insert(
            "tests", case_id=self.case_id, setup_id=setup, kind="search", state="running"
        )
        approve_test(
            self.plans["failing"],
            self.access,
            self.approvals,
            test,
            list(requests),
            most_requests,
        )
        return test

    def rows(self) -> list[dict]:
        return self.database.select("requests", case_id=self.case_id)

    def everything_saved(self) -> str:
        """The whole database as text, to search for a secret."""
        return "\n".join(self.database._connection.iterdump())

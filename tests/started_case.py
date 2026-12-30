"""Takes a made-up case through the real start, up to the moment a request can be sent."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from made_up_case import CASE, setups, write_case

from whodiffit.case import load_case
from whodiffit.db import Database
from whodiffit.investigation import start_case
from whodiffit.runner.guard import Planned, approve_test
from whodiffit.runner.http import Sent

TOKENS = {
    "CUSTOMER_A_TOKEN": "made-up-token-for-1001",
    "CUSTOMER_B_TOKEN": "made-up-token-for-1002",
}
REGION = "/settings/region"


class StartedCase:
    """Has everything that `start_case` returns, and `shown`: each question as the user sees it."""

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
        **options: Any,
    ):
        text = CASE.replace("http://127.0.0.1:8000", address)
        text = text.replace("request_timeout_seconds = 5", f"request_timeout_seconds = {timeout}")
        defaults = setups()
        write_case(folder, change(text), working or defaults[0], failing or defaults[1])
        self.shown: list[str] = []
        self._answers = list(answers)
        self.database = database
        case = load_case(folder)
        self.started = start_case(case, database, environment, self.answer, **options)

    def around(self, started: Any) -> StartedCase:
        """The same helpers for a case that something else has started."""
        self.started, self.database = started, started.runner._database
        return self

    def __getattr__(self, name: str) -> Any:
        return getattr(self.__dict__["started"], name)

    def answer(self, question: str) -> bool:
        self.shown.append(question)
        return self._answers.pop(0) if self._answers else True

    def send(self, role="working", template="tested", swapped=frozenset(), **options) -> Sent:
        return self.sender.send(Planned(role, template, swapped), purpose="test", **options)

    def new_test(self) -> int:
        return self.database.insert(
            "tests",
            case_id=self.case_id,
            setup_id=self.setup_ids["failing"],
            kind="search",
            state="running",
        )

    def approve_test(self, *templates: str, most_requests: int = 30) -> int:
        """A test that changes data in the failing setup. Returns its row."""
        test = self.new_test()
        requests = [Planned("failing", template) for template in templates]
        plan = self.plans["failing"]
        approve_test(plan, self.access, self.approvals, test, requests, most_requests)
        return test

    def approve_region(self, **options) -> int:
        """The test that most tests here need: change the region, and undo it."""
        names = [f"check {REGION}", f"apply {REGION}", f"undo {REGION}", "tested"]
        return self.approve_test(*names, **options)

    def rows(self) -> list[dict]:
        return self.database.select("requests", case_id=self.case_id)

    def everything_saved(self) -> str:
        """The whole database as text, to search for a secret."""
        return "\n".join(self.database._connection.iterdump())


def with_change(**values: Any) -> Callable[[str], str]:
    """Edits the change of the region in case.toml, such as `most_checks=3`."""

    def change(text: str) -> str:
        start = text.index('kind = "server"')
        end = text.index("[[changes]]", start)
        part = text[start:end]
        for name, value in values.items():
            written = str(value).lower() if isinstance(value, bool) else value
            part = re.sub(rf"^{name} = .*\n", "", part, flags=re.MULTILINE).rstrip("\n")
            part += f"\n{name} = {written}\n"
        return text[:start] + part + "\n" + text[end:]

    return change

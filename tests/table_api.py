"""Stands in for the network: a function says how the API answers each combination of changes."""

from collections.abc import Callable
from typing import Any

from made_up_case import setups

from whodiffit.redact import Hidden
from whodiffit.runner.checks import HiddenReply
from whodiffit.runner.http import Sent
from whodiffit.runner.proof import SETUP_OF, UNCHANGED

ANSWERS = {
    "pass": (200, {"orders": []}),
    "target failure": (403, {"code": "permission_missing"}),
    "unclear": (500, {"code": "internal_error"}),
}


def with_headers(*names: str, testable: tuple[str, ...] | None = None) -> dict[str, Any]:
    """A case where only these headers differ. All or some can be changed in the request."""
    pair = setups()
    for setup, value in zip(pair, ("good", "bad"), strict=True):
        setup |= {"settings": {}, "permissions": []}
        setup["request"]["headers"] = {f"x-{name}": value for name in names}
    changes = "".join(
        f'\n[[changes]]\nkind = "request"\npath = "/request/headers/x-{name}"\n'
        for name in (names if testable is None else testable)
    )

    def change(text: str) -> str:
        text = text.replace('unordered = ["/permissions"]\n', "")
        text = text.replace('changes_every_run = ["/request/headers/x-sent-at"]\n', "")
        return text[: text.index("[[changes]]")] + changes

    return {"working": pair[0], "failing": pair[1], "change": change}


class TableApi:
    """`answer(bad)` gets the names of the headers that have their failing value."""

    def __init__(
        self, started, answer: Callable[[frozenset[str]], str], replies: dict | None = None
    ):
        self.started = started
        self.answer = answer
        self.sent: list[tuple[str, str]] = []  # the purpose and the answer
        self.replies = ANSWERS | (replies or {})
        self.hidden: dict[str, HiddenReply] = {}
        self.role = ""  # the setup of the current request, for a cause that is in no file
        self.names = {
            path: path.removeprefix("/request/headers/x-") for path in started.difference_ids
        }
        started.sender.send = self.send

    def send(self, planned, *, timeout=5.0, limit="normal", **row) -> Sent:
        swapped = {self.names[path] for path in planned.swapped}
        is_failing = planned.role == "failing"
        bad = set(self.names.values()) - swapped if is_failing else swapped
        self.role = planned.role
        name = self.answer(frozenset(bad))
        if name not in self.hidden:
            status, body, *headers = self.replies[name]
            content = {"status": status, "headers": headers[0] if headers else {}, "body": body}
            hidden = self.started.access.hider.hide_json(content)
            self.hidden[name] = HiddenReply(status, hidden)
        row |= {
            "request_json": Hidden('{"made": "up"}'),
            "response_json": self.hidden[name].content,
        }
        request_id = self.started.limits.reserve_request(timeout, limit=limit, sent_at=1.0, **row)
        self.sent.append((row["purpose"], name))
        return Sent(request_id, self.hidden[name])

    def cause(self, *names: str) -> int:
        paths = {f"/request/headers/x-{name}" for name in names}
        units = [u for u in self.started.runner.units if u.differences[0].path in paths]
        return self.started.runner.add_cause(units, "search")

    def row(self, cause: int) -> dict[str, Any]:
        (row,) = self.started.database.select("causes", id=cause)
        return row


def save_tests(started, cause: int, **results: str) -> None:
    """Rows of finished tests, such as `repair_1="pass"`, with three readings for each part."""
    (row,) = started.database.select("causes", id=cause)
    for name, result in results.items():
        kind, _, number = name.partition("_")
        role = SETUP_OF[kind]
        test = started.database.insert(
            "tests",
            case_id=started.case_id,
            setup_id=started.setup_ids[role],
            change_set_id=row["change_set_id"],
            cause_id=cause,
            kind=kind,
            round=int(number),
            state="finished",
            result=result,
            valid=1,
        )
        for purpose, reading in (
            ("before", UNCHANGED[role]), ("test", result), ("after", UNCHANGED[role]),
        ):  # fmt: skip
            for _ in range(3):
                request = started.limits.reserve_request(1, purpose=purpose, test_id=test)
                started.database.update(
                    "requests", request, result=reading, request_json=Hidden('{"made": "up"}')
                )

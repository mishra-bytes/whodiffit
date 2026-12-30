"""The fault file: what the practice API reads once, when it starts (docs/TESTING.md section 4).

A setting is named by where it is: `header.x-api-version`, `query.currency`, or
`body.delivery.country`. `setting.region` is kept on the server, and `hidden.plan` is something that
only the provider knows. The value `{ missing = true }` means that the request does not have it.
"""

import json
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

PLACES = ("header", "query", "body", "setting", "hidden")
MISSING = {"missing": True}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Customer(Strict):
    id: str
    token: str


class Customers(Strict):
    working: Customer
    failing: Customer


class Reply(Strict):
    """A rule, or one row of the expected results. An empty code means a normal, good reply."""

    when: dict[str, JsonValue]
    status: int = 200
    code: str = ""
    message: str = ""


class Write(Strict):
    """How one request that changes something (POST, PUT or DELETE) behaves."""

    does: Literal[
        "normal",
        "slow",  # the reply comes at once, and the change works only later
        "lost reply",  # it is carried out at once, and the reply comes too late
        "late",  # the reply comes too late, and only then it is carried out
        "never",  # the reply comes too late, and it is not carried out
        "refused",  # an error at once, and it is not carried out
        "error but done",  # an error at once, although it is carried out
    ]
    seconds: float = Field(default=0, ge=0)  # how late


class Answer(Strict):
    """How a number of tested requests in a row are answered, whichever customer sends them."""

    gives: Literal[
        "right",  # what the rules say
        "works",
        "fails",  # the error of the first rule that has one
        "unclear",  # another error
        "rate limit",
        "redirect",
        "too large",
        "slow",  # what the rules say, but late
    ]
    times: int = Field(default=1, ge=1)
    seconds: float = Field(default=0, ge=0)  # what a rate limit asks to wait, or how late it is


class Fault(Strict):
    customers: Customers
    # Every setting that differs, as [working value, failing value].
    differences: dict[str, tuple[JsonValue, JsonValue]]
    # The settings that can change the result. All others must make no difference.
    matters: list[str]
    # The first rule that matches gives the reply. If none matches, the request works.
    rules: list[Reply]
    # The result for every combination of the settings that matter. Written by hand and used only
    # by tests, so that a mistake in the rules is noticed.
    expected: list[Reply] = Field(min_length=1)
    # The first request that changes something behaves like the first one here, and so on. After the
    # last one, all are normal.
    writes: list[Write] = []
    # The first tested request is answered like the first one here, and so on. After the last one,
    # the list starts again, or the last one goes on. A long row of wrong answers makes a burst.
    answers: list[Answer] = []
    answers_start_again: bool = True

    @model_validator(mode="after")
    def names_are_known(self) -> Fault:
        for name in self.differences:
            if name.partition(".")[0] not in PLACES:
                raise ValueError(f"{name} must start with one of {PLACES}")
            if name.startswith(("setting.", "hidden.")) and MISSING in self.differences[name]:
                raise ValueError(f"{name} is on the server, so it cannot be missing")
        used = {name for reply in self.rules + self.expected for name in reply.when}
        if unknown := set(self.matters) - self.differences.keys():
            raise ValueError(f"these are not in [differences]: {sorted(unknown)}")
        if unlisted := used - set(self.matters):
            raise ValueError(f"these are used but not listed in matters: {sorted(unlisted)}")
        return self

    def answer(self, number: int) -> Answer:
        """How the tested request with this number is answered. The first one has number 0."""
        every = [answer for answer in self.answers for _ in range(answer.times)]
        if not every:
            return Answer(gives="right")
        last = len(every) - 1
        return every[number % len(every) if self.answers_start_again else min(number, last)]

    def server_settings(
        self, place: Literal["setting", "hidden"] = "setting"
    ) -> dict[str, dict[str, JsonValue]]:
        """The settings each customer starts with, by customer ID."""
        kept = {
            name.partition(".")[2]: values
            for name, values in self.differences.items()
            if name.startswith(f"{place}.")
        }
        return {
            self.customers.working.id: {name: values[0] for name, values in kept.items()},
            self.customers.failing.id: {name: values[1] for name, values in kept.items()},
        }


def load_fault(file: Path) -> Fault:
    return Fault.model_validate(tomllib.loads(file.read_text(encoding="utf-8")))


def same(first: JsonValue, second: JsonValue) -> bool:
    """Python's `==` treats `true` and `1` as equal. An API does not."""
    return json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)

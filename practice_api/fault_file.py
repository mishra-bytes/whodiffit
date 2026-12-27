"""The fault file: what the practice API reads once, when it starts (docs/TESTING.md section 4).

A setting is named by where it is: `header.x-api-version`, `query.currency`, `body.item`, or
`setting.region` for one that is kept on the server.
"""

# shortcut: a value cannot be "missing", and only the top level of a body can be named. Add both
# when a development case in step 11 needs them.

import json
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

PLACES = ("header", "query", "body", "setting")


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

    @model_validator(mode="after")
    def names_are_known(self) -> Fault:
        for name in self.differences:
            if name.partition(".")[0] not in PLACES:
                raise ValueError(f"{name} must start with one of {PLACES}")
        used = {name for reply in self.rules + self.expected for name in reply.when}
        if unknown := set(self.matters) - self.differences.keys():
            raise ValueError(f"these are not in [differences]: {sorted(unknown)}")
        if unlisted := used - set(self.matters):
            raise ValueError(f"these are used but not listed in matters: {sorted(unlisted)}")
        return self

    def server_settings(self) -> dict[str, dict[str, JsonValue]]:
        """The settings each customer starts with, by customer ID."""
        kept = {
            name.removeprefix("setting."): values
            for name, values in self.differences.items()
            if name.startswith("setting.")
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

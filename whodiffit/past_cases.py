"""Finds finished cases with the same API and failure (docs/ARCHITECTURE.md section 12).

What the user reads before they allow a case is exactly what the agent can get of it. So it is made
here once, and only for the cases that match.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from whodiffit.db import Database
from whodiffit.redact import Hidden, Hider, has_hidden_value

MOST_CASES = 5
MOST_CHARACTERS = 1_400  # for each case, so that five always fit into one result of the agent
LONGEST_NAME = 200
SAME = ("api", "endpoint", "failure_status", "failure_code")
LABELS = ("Verified", "Unconfirmed", "Not testable", "Ruled out")  # the most useful first


@dataclass(frozen=True)
class PastCase:
    id: int
    name: str  # hidden again for this case, and short
    date: str
    content: dict[str, Any]  # all that the agent can get


@dataclass(frozen=True)
class PastCases:
    """What the user allowed, and how many more cases matched."""

    allowed: Sequence[PastCase] = ()
    more: int = 0


def matching_cases(database: Database, case_id: int, hider: Hider) -> tuple[list[PastCase], int]:
    """The newest ones that match exactly, and how many match in all."""
    (this,) = database.select("cases", id=case_id)
    same = {name: this[name] for name in SAME}
    if any(isinstance(value, Hidden) and has_hidden_value(value.text) for value in same.values()):
        return [], 0  # the same name can stand for another value there, so nobody can compare them
    if same["failure_code"] is None or same["failure_code"].text == "{}":
        return [], 0  # the case names no error code, only that something is in the reply
    found = database.select("cases", state="finished", **same)
    found = sorted((row for row in found if row["id"] != case_id), key=newest_last)[::-1]
    return [past_case(database, row, hider) for row in found[:MOST_CASES]], len(found)


def newest_last(row: dict[str, Any]) -> tuple[float, int]:
    return row["finished_at"], row["id"]


def is_too_long(content: dict[str, Any]) -> bool:
    return len(json.dumps(content, ensure_ascii=False)) > MOST_CHARACTERS  # as it is sent


def past_case(database: Database, row: dict[str, Any], hider: Hider) -> PastCase:
    """Its causes with their labels, and the settings. No value, reply or word of an AI is in it."""

    def hidden(saved: Hidden) -> str:
        # It was hidden for its own case. A name in it, such as `[CUSTOMER_A_ID]`, stands for
        # something else there, so it is marked. A secret of this case can also be in it.
        return hider.hide(saved.text).text

    paths = {
        each["id"]: hidden(each["path"])
        for each in database.select("differences", case_id=row["id"])
    }
    causes = sorted(
        database.select("causes", case_id=row["id"]),
        key=lambda cause: (LABELS.index(cause["label"] or "Unconfirmed"), -cause["id"]),
    )
    name = hidden(row["name"])
    if len(name) > LONGEST_NAME:
        name = f"{name[:LONGEST_NAME]}..."
    date = datetime.fromtimestamp(row["finished_at"], UTC).strftime("%Y-%m-%d")
    content: dict[str, Any] = {"name": name, "finished": date, "causes": [], "more_causes": 0}
    for cause in causes:
        members = database.select("change_set_members", change_set_id=cause["change_set_id"])
        shown = {
            "label": cause["label"],
            "label_reason": cause["label_reason"],
            "settings": [paths[each["difference_id"]] for each in members],
        }
        longer = content | {"causes": [*content["causes"], shown]}
        if not content["causes"]:  # the most useful one is never left out as a whole
            while is_too_long(longer) and shown["settings"]:
                shown["settings"].pop()
                shown["more_settings"] = shown.get("more_settings", 0) + 1
        if is_too_long(longer):
            content["more_causes"] += 1
        else:
            content = longer
    return PastCase(row["id"], name, date, content)

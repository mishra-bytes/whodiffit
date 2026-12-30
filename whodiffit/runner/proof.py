"""Works out labels from saved rows only (docs/TEST_ENGINE.md section 6).

Nothing else writes a label. It needs no AI provider and no API, so running it again on a saved case
gives the same label.
"""

import json
from typing import Any, Literal

from whodiffit.case import Role
from whodiffit.db import Database
from whodiffit.runner.checks import Result
from whodiffit.runner.repeats import settled

type Kind = Literal["repair", "break"]
type Label = Literal["Verified", "Ruled out", "Unconfirmed", "Not testable"]

SETUP_OF: dict[Kind, Role] = {"repair": "failing", "break": "working"}
HOPED: dict[Kind, Result] = {"repair": "pass", "break": "target failure"}
UNCHANGED: dict[Role, Result] = {"working": "pass", "failing": "target failure"}


def set_label(database: Database, cause_id: int) -> Label:
    label, reason = work_out(database, cause_id)
    latest = {test["kind"]: test["id"] for test in tests_of(database, cause_id)}
    database.update(
        "causes",
        cause_id,
        label=label,
        label_reason=reason,
        repair_test_id=latest.get("repair"),
        break_test_id=latest.get("break"),
    )
    return label


def work_out(database: Database, cause_id: int) -> tuple[Label, str]:
    """The label and its reason. The reason has only fixed words, and no case data."""
    (cause,) = database.select("causes", id=cause_id)
    (case,) = database.select("cases", id=cause["case_id"])
    rules = json.loads(case["rules_json"].text)["repeat_rules"]
    possible = testable_kinds(database, cause["change_set_id"])
    if not possible:
        return "Not testable", (
            "Neither test was possible, because case.toml does not define this whole change in "
            "either setup."
        )
    tests = {(test["kind"], test["round"]): test for test in tests_of(database, cause_id)}
    if not tests:
        return "Unconfirmed", "Not run. The case ended before this cause was tested."
    results: dict[tuple[Kind, int], Result | None] = {}
    said: dict[tuple[Kind, int], str] = {}
    for number in range(1, rules["rounds"] + 1):
        for kind in HOPED:
            test = tests.get((kind, number))
            result, words = outcome(database, test, kind, rules, kind in possible)
            results[kind, number], said[kind, number] = result, f"The {kind} test {words}."

    # Once round 2 has begun, it can only confirm. It never makes a cause Ruled out.
    if any(number > 1 for _, number in tests):
        wrong = [key for key, result in results.items() if result != HOPED[key[0]]]
        in_order = [
            tests[kind, number]["id"] for kind, number in results if (kind, number) in tests
        ]
        if in_order != sorted(in_order):
            return (
                "Unconfirmed",
                "The saved tests are not in the order repair, break, repair, break.",
            )
        if not wrong:
            return "Verified", (
                "This change repaired the failing setup and broke the working one in both rounds, "
                "under the conditions tested."
            )
        words = " ".join(f"Round {number}: {said[kind, number]}" for kind, number in wrong)
        return "Unconfirmed", f"The two rounds did not both work. {words}"

    first = results["repair", 1], results["break", 1]
    if first == ("target failure", "pass"):
        return "Ruled out", (
            "This exact change did not affect the target failure in either direction. It can "
            "still be part of a larger cause."
        )
    if first == ("pass", "target failure"):
        return "Unconfirmed", "Round 1 worked in both directions, but round 2 did not run."
    if first == ("pass", "pass"):
        return "Unconfirmed", "It repairs the failing setup. It does not break the working one."
    if first == ("target failure", "target failure"):
        return "Unconfirmed", "It breaks the working setup. It does not repair the failing one."
    return "Unconfirmed", f"{said['repair', 1]} {said['break', 1]}"


def shown_by(database: Database, cause_id: int) -> dict[Kind, Result | None]:
    """What each direction showed in round 1, to choose what to test next. It is not a label.

    Once round 2 has begun, neither direction points anywhere: both worked, or the rounds disagree.
    """
    (cause,) = database.select("causes", id=cause_id)
    tests = {(test["kind"], test["round"]): test for test in tests_of(database, cause_id)}
    if any(number > 1 for _, number in tests):
        return dict.fromkeys(HOPED)
    (case,) = database.select("cases", id=cause["case_id"])
    rules = json.loads(case["rules_json"].text)["repeat_rules"]
    return {
        kind: outcome(database, tests.get((kind, 1)), kind, rules, is_possible=True)[0]
        for kind in HOPED
    }


def tests_of(database: Database, cause_id: int) -> list[dict[str, Any]]:
    """The repair and break tests of a cause, the first round first."""
    return sorted(database.select("tests", cause_id=cause_id), key=lambda test: test["round"])


def testable_kinds(database: Database, change_set_id: int) -> list[Kind]:
    """The directions in which every part of the set can be changed."""
    members = database.select("change_set_members", change_set_id=change_set_id)
    parts = [database.select("differences", id=each["difference_id"])[0] for each in members]
    return [
        kind
        for kind, role in SETUP_OF.items()
        if all(part[f"change_type_in_{role}"] != "not testable" for part in parts)
    ]


def outcome(
    database: Database,
    test: dict[str, Any] | None,
    kind: Kind,
    rules: dict[str, Any],
    is_possible: bool,
) -> tuple[Result | None, str]:
    """The result that may be used as evidence, if any, and what happened in words."""
    if not is_possible:
        return None, "is not possible, because case.toml does not define this whole change there"
    if test is None:
        return None, "did not run"
    if test["state"] != "finished":
        why = test["invalid_reason"] or "The program stopped."
        return None, f"did not finish ({why.rstrip('.')})"
    if test["valid"] != 1:
        why = test["invalid_reason"] or "The reason is not known."
        return None, f"finished, but it is not valid ({why.rstrip('.')})"
    if not is_supported(database, test, UNCHANGED[SETUP_OF[kind]], rules):
        return None, "is not valid, because its saved requests do not support its result"
    if test["result"] == "unclear":
        return "unclear", "finished, but its result is unclear"
    return test["result"], f"gave a {test['result']}"


def is_supported(
    database: Database, test: dict[str, Any], unchanged: Result, rules: dict[str, Any]
) -> bool:
    """Work the test out again from its readings, and check that every change was undone."""
    rows = database.select("requests", test_id=test["id"])

    def again(purpose: str, rule: str) -> Result | None:
        # A row without a result is not a reading, such as a reply that only limits the rate.
        readings = [row["result"] for row in rows if row["purpose"] == purpose and row["result"]]
        return settled(readings, rules[rule])

    return (
        again("before", "unchanged") == unchanged
        and again("test", "test") == test["result"]
        and again("after", "unchanged") == unchanged
        and all(
            change["state"] == "restored"
            for change in database.select("changes", test_id=test["id"])
        )
    )

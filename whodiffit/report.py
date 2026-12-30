"""Builds and saves the report of a case (docs/PRD.md section 8).

It reads saved rows only, so it also works for a case that crashed. `content_of` collects what the
report says, and `markdown_of` writes it down. Text from a case, an API or a file is only ever shown
inside a code block, so it cannot add a link or load an image (docs/SECURITY.md section 7).
"""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations
from math import comb
from typing import Any

from whodiffit.compare import Difference, Unit, make_units, names_in
from whodiffit.db import Database
from whodiffit.redact import Hidden, Hider, check_saved, without_secrets
from whodiffit.runner.changes import leftovers
from whodiffit.runner.proof import (
    HOPED,
    SETUP_OF,
    UNCHANGED,
    set_label,
    shown_by,
    tests_of,
)
from whodiffit.runner.runner import DECLINED, paths_of
from whodiffit.runner.search import sets_with_manual, types_of, worked_one_way

LONGEST_REPLY = 4_000  # characters of one request or reply. The database has all of it.
MOST_LISTED = 50  # sets in one line that are named one by one
LABELS = ("Verified", "Unconfirmed", "Not testable", "Ruled out")

type Paths = frozenset[str]


def save_report(database: Database, case_id: int) -> None:
    """Build the report once and save it. The labels come first, because a crash can leave none."""
    for cause in database.select("causes", case_id=case_id):
        if cause["label"] is None:
            set_label(database, cause["id"])
    if database.hider is None:
        # After a crash the credentials are not known. Only text that was hidden before is used, and
        # it is checked again by field name and shape.
        database.hider = Hider([])
    # Its texts are hidden already, and must not be hidden a second time.
    content = json.dumps(content_of(database, case_id), default=lambda hidden: hidden.text)
    markdown = markdown_of(json.loads(content))
    database.insert(
        "reports", case_id=case_id, content_json=Hidden(content), markdown=Hidden(markdown)
    )


# --- What the saved rows say


@dataclass(frozen=True)
class NotExplored:
    """What was not tested. Each set is given by the paths of its differences."""

    not_testable: list[Paths]  # units that cannot be changed in at least one of the setups
    declined: list[Paths]
    manual_sets: list[Paths]  # not tested: over the most sets, or not reached or not finished
    single_units: list[Paths]
    pairs: list[Paths]  # without those in `manual_sets`
    larger_sets: bool  # whether any set of three or more was not tested


def saved_sets(database: Database, case_id: int) -> dict[int, Paths]:
    """The paths of the differences in every set of changes, by its row."""
    paths = {row["id"]: row["path"].text for row in database.select("differences", case_id=case_id)}
    return {
        row["id"]: frozenset(
            paths[member["difference_id"]]
            for member in database.select("change_set_members", change_set_id=row["id"])
        )
        for row in database.select("change_sets", case_id=case_id)
    }


def saved_units(database: Database, case_id: int) -> list[Unit]:
    """What can be changed on its own: each confirmed group, and every other difference."""
    rows = database.select("differences", case_id=case_id)
    found = [
        Difference(
            row["path"].text,
            None,
            None,
            type_in_working=row["change_type_in_working"],
            type_in_failing=row["change_type_in_failing"],
        )
        for row in rows
    ]
    path_of = {row["id"]: row["path"].text for row in rows}
    groups = [
        [
            path_of[member["difference_id"]]  # saved in the order of the group
            for member in database.select("change_set_members", change_set_id=row["id"])
        ]
        for row in database.select("change_sets", case_id=case_id, group_kind="confirmed")
    ]
    return make_units(found, groups)


def not_explored(database: Database, case_id: int) -> NotExplored:
    units = saved_units(database, case_id)
    sets = saved_sets(database, case_id)
    tests = {
        paths: database.select("tests", change_set_id=number) for number, paths in sets.items()
    }
    # A result that is not valid is thrown out, so its set counts as not tested.
    reached = {paths for paths, rows in tests.items() if any(row["valid"] == 1 for row in rows)}
    declined = [
        paths
        for paths, rows in tests.items()
        if any(row["invalid_reason"] == DECLINED for row in rows)
    ]

    def not_reached(wanted: list[list[Unit]]) -> list[Paths]:
        found = [frozenset(paths_of(each)) for each in wanted]
        return [paths for paths in found if paths not in reached and paths not in declined]

    one_way = []
    for cause in database.select("causes", case_id=case_id):
        members = [unit for unit in units if paths_of([unit]) <= sets[cause["change_set_id"]]]
        if worked_one_way(members, shown_by(database, cause["id"])):
            one_way.append(members)
    manual_sets = not_reached(sets_with_manual(units, one_way))
    testable = [unit for unit in units if "not testable" not in types_of(unit)]
    pairs = not_reached([list(pair) for pair in combinations(testable, 2)])
    return NotExplored(
        [frozenset(paths_of([u])) for u in units if "not testable" in types_of(u)],
        declined,
        manual_sets,
        not_reached([[unit] for unit in units if types_of(unit) == {"automatic"}]),
        [pair for pair in pairs if pair not in manual_sets],
        sum(sum(paths_of([u]) <= paths for u in testable) > 2 for paths in reached)
        < sum(comb(len(testable), size) for size in range(3, len(testable) + 1)),
    )


def smaller_sets(database: Database, case_id: int, cause: dict[str, Any]) -> str:
    """What leaving out one unit of a Verified set showed (docs/TEST_ENGINE.md section 7.3)."""
    sets = saved_sets(database, case_id)
    causes = {sets[row["change_set_id"]]: row for row in database.select("causes", case_id=case_id)}
    own = sets[cause["change_set_id"]]
    members = [
        paths_of([unit]) for unit in saved_units(database, case_id) if paths_of([unit]) <= own
    ]
    if len(members) == 1:
        return "one unit"
    if any(row["label"] == "Verified" and paths < own for paths, row in causes.items()):
        return "a smaller set is Verified"
    (case,) = database.select("cases", id=case_id)
    last = database.select("tests", case_id=case_id)[-1]
    # Nothing is claimed about a set whose tests stopped the case, also if one of them was valid.
    unsure = last["cause_id"] if case["state"] == "stopped" and last["valid"] != 1 else None
    for member in members:
        smaller = causes.get(own - member)
        is_known = smaller is not None and smaller["id"] != unsure
        shown = shown_by(database, smaller["id"]) if is_known else {}
        if not any(shown.get(kind) == UNCHANGED[SETUP_OF[kind]] for kind in HOPED):
            return "not known"
    return "rejected"


# --- What the report says


def content_of(database: Database, case_id: int) -> dict[str, Any]:
    """Everything in the report. Text from the case is `Hidden`, and the rest is our own."""
    (case,) = database.select("cases", id=case_id)
    rules = json.loads(case["rules_json"].text)
    roles = {row["id"]: row["role"] for row in database.select("setups", case_id=case_id)}
    differences = database.select("differences", case_id=case_id)
    numbers = {row["path"].text: number for number, row in enumerate(differences, start=1)}
    sets = saved_sets(database, case_id)

    units = saved_units(database, case_id)
    in_order = [each.path for unit in units for each in unit.differences]

    def numbered(paths: Paths) -> list[int]:
        """By number, but a confirmed group keeps the order in which it must be changed."""
        return [numbers[path] for path in in_order if path in paths]

    needs_new_credential = {
        change["path"]
        for change in rules["changes"]
        if change.get("new_credential") and change["setup"] == "failing"
    }

    causes = [
        {
            "id": row["id"],
            "suggested_by": row["suggested_by"],
            "differences": numbered(sets[row["change_set_id"]]),
            "label": row["label"],
            "reason": row["label_reason"],
            "tests": [test["id"] for test in tests_of(database, row["id"])],
            "worked_in": worked_in(database, row["id"]),
            "smaller_sets": (
                smaller_sets(database, case_id, row) if row["label"] == "Verified" else None
            ),
            "reason_by_ai": checked_text(row["reason"]),
            "fix_by_ai": checked_text(row["suggested_fix"]),
            "quotes": [
                {
                    "file": checked_text(quote["source_file"]),
                    "first_line": quote["start_line"],
                    "last_line": quote["end_line"],
                    "part_from": part_from(database, case_id, quote),
                    "text": checked_text(quote["quote"]),
                }
                for quote in database.select("evidence", cause_id=row["id"])
            ],
        }
        for row in database.select("causes", case_id=case_id)
    ]
    tests, replies = [], {}
    for row in database.select("tests", case_id=case_id):
        role = roles[row["setup_id"]]
        readings: dict[str, list[str]] = {}
        for request in database.select("requests", test_id=row["id"]):
            if request["result"] is None:
                continue  # it was not a reading of the tested request
            readings.setdefault(request["purpose"], []).append(request["result"])
            add_reply(replies, role, row["id"], request)
        tests.append(
            {
                "id": row["id"],
                "kind": row["kind"],
                "round": row["round"],
                "cause": row["cause_id"],
                "setup": role,
                "differences": numbered(sets.get(row["change_set_id"], frozenset())),
                "state": row["state"],
                "result": row["result"],
                "is_valid": row["valid"] == 1,
                "reason": row["invalid_reason"],
                "readings": readings,
            }
        )
    left = not_explored(database, case_id)
    return {
        "case": {
            "id": case_id,
            "name": checked(case["name"]),
            "api": checked(case["api"]),
            "endpoint": checked(case["endpoint"]),
            "mode": case["mode"],
            "state": case["state"],
            "stop_reason": case["stop_reason"],
            "started_at": case["started_at"],
            "finished_at": case["finished_at"],
        },
        "failure": checked(Hidden(json.dumps(rules["failure"]))),
        "requests": {"used": database.used(case_id)[0], "limit": rules["limits"]["requests"]},
        "minutes": rules["limits"]["minutes"],
        "ai": ai_of(database, case_id, rules["limits"]),
        "changes_left": [change["id"] for change in leftovers(database, case_id)],
        "differences": [
            {
                "number": numbers[row["path"].text],
                "path": checked(row["path"]),
                "working": checked(row["working_value"], row["path"]),
                "failing": checked(row["failing_value"], row["path"]),
                "change_in_working": row["change_type_in_working"],
                "change_in_failing": row["change_type_in_failing"],
                "changes_every_run": row["changes_every_run"] == 1,
                "fix_needs_new_credential": row["path"].text in needs_new_credential,
            }
            for row in differences
        ],
        "groups": [numbered(paths_of([unit])) for unit in units if len(unit.differences) > 1],
        "causes": causes,
        "tests": tests,
        "replies": list(replies.values()),
        "not_explored": {
            name: [numbered(paths) for paths in getattr(left, name)]
            for name in ("not_testable", "declined", "manual_sets", "single_units", "pairs")
        }
        | {"larger_sets": left.larger_sets},
        "left_out": [checked(Hidden(place)) for place in database.left_out(case_id)],
    }


def worked_in(database: Database, cause_id: int) -> list[str]:
    shown = shown_by(database, cause_id)
    return [kind for kind in HOPED if shown[kind] == HOPED[kind]]


def checked(saved: Hidden | None, path: Hidden | None = None) -> Hidden | None:
    """Saved text, checked again by field name and shape, in case somebody edited the database."""
    if saved is None:
        return None
    return Hidden(check_saved(saved, () if path is None else names_in(path.text)))


def checked_text(saved: Hidden | None) -> Hidden | None:
    """The same for free text, which stays as it is written, also if it is JSON."""
    return None if saved is None else Hidden(without_secrets(saved.text))


def ai_of(database: Database, case_id: int, limits: dict[str, Any]) -> dict[str, Any] | None:
    """What the AI used, and its closing note. None if it did not start."""
    if not database.select("steps", case_id=case_id, kind="start"):
        return None
    _, calls, cost = database.used(case_id)
    replies = [  # one without content was sent just before a crash
        json.loads(row["content_json"].text)
        for row in database.select("steps", case_id=case_id, kind="reply")
        if row["content_json"] is not None
    ]
    note = next((each for each in replies if each.get("is_closing_note") and each["text"]), None)
    return {
        "steps": calls,
        "most_steps": limits["agent_steps"],
        "dollars": cost / 1_000_000,
        "most_dollars": limits["ai_dollars"],
        "problems": [each["problem"] for each in replies if "problem" in each],
        "note": None if note is None else checked_text(Hidden(note["text"])),
        "words_left_out": 0 if note is None else note["words_left_out"],
    }


def add_reply(replies: dict, role: str, test_id: int, request: dict[str, Any]) -> None:
    """Keep the first request and reply of each kind, and count the others like it."""
    reply = request["response_json"]
    status = None if reply is None else json.loads(reply.text)["status"]
    error = None if request["error"] is None else request["error"].text
    key = role, request["result"], status, error
    if key in replies:
        replies[key]["count"] += 1
        return
    replies[key] = {
        "setup": role,
        "result": request["result"],
        "count": 1,
        "test": test_id,
        "request": checked(request["request_json"]),
        "reply": checked(reply),
        "error": checked(request["error"]),
    }


# --- How it is written


def markdown_of(content: dict[str, Any]) -> str:
    case = content["case"]
    name = "\n".join(f"{key}: {json.dumps(case[key])}" for key in ("name", "api", "endpoint"))
    parts = [
        f"# Report of case {case['id']}",
        block(name),
        *result_of(content),
        "## What to do next",
        *next_steps(content),
        "## The failure",
        "A reply counts as the target failure if it matches this:",
        block(indented(content["failure"])),
        starting_checks(content),
        "## The differences",
        block("\n".join(difference_lines(content["differences"]))),
        *(
            f"Differences {and_list(group)} always change together, in this order."
            for group in content["groups"]
        ),
        "## What was tested",
        *what_was_tested(content),
        *quotes_of(content),
        "## Requests and replies",
        "The first request and reply of each kind. Secrets are hidden.",
        *replies_of(content),
        "## What this result does not cover",
        bullets(not_covered(content)),
        *written_by_the_ai(content),
    ]
    return "\n\n".join(parts) + "\n"


def block(text: str) -> str:
    """A code block that the text inside cannot end."""
    longest = max(map(len, re.findall("`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"


def bullets(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)


def table(names: list[str], rows: list[list[Any]]) -> str:
    """Only for our own words and numbers, never for text from a case."""
    lines = [names, ["---"] * len(names), *rows]
    return "\n".join(f"| {' | '.join(map(str, line))} |" for line in lines)


def and_list(numbers: list[int]) -> str:
    return " and ".join(map(str, numbers))


def indented(text: str) -> str:
    """JSON that is easier to read, and not longer than a person would read."""
    pretty = json.dumps(json.loads(text), indent=2)
    if len(pretty) > LONGEST_REPLY:
        return f"{pretty[:LONGEST_REPLY]}\n... ({len(pretty)} characters in all)"
    return pretty


def start_results(content: dict[str, Any]) -> dict[str, Any]:
    """Only of the starting checks that finished."""
    return {
        test["setup"]: test["result"]
        for test in content["tests"]
        if test["kind"] == "start" and test["state"] == "finished"
    }


def is_start_confirmed(content: dict[str, Any]) -> bool:
    return start_results(content) == UNCHANGED


def is_start_wrong(content: dict[str, Any]) -> bool:
    return any(result != UNCHANGED[role] for role, result in start_results(content).items())


def verified(content: dict[str, Any]) -> list[dict[str, Any]]:
    """The Verified causes, the smallest first."""
    found = [cause for cause in content["causes"] if cause["label"] == "Verified"]
    return sorted(found, key=lambda cause: (len(cause["differences"]), cause["id"]))


def result_of(content: dict[str, Any]) -> list[str]:
    case, found = content["case"], verified(content)
    if found:
        cause = found[0]
        parts = [
            f"**Result: a cause is Verified.** It is cause {cause['id']}, with "
            f"{differences_words(cause['differences'])}. {cause['reason']}",
            {
                "one unit": "This cause has only one part, so nothing could be left out.",
                "rejected": "No single unit could be removed in these tests.",
                "not known": "Verified, may not be minimal: for at least one part, it is not known "
                "whether the cause works without it.",
            }[cause["smaller_sets"]],
        ]
    elif is_start_confirmed(content):
        parts = ["**Result: the cause is not proven.** No cause passed both tests in both rounds."]
    elif not is_start_wrong(content):
        parts = [
            "**Result: inconclusive.** The starting check did not finish, so no cause was tested."
        ]
    else:
        parts = [
            "**Result: inconclusive.** The two setups did not both give their expected result at "
            "the start, so no cause was tested."
        ]
    if case["state"] == "stopped":
        parts.append(f"**The case stopped early.** {case['stop_reason']}")
    if content["changes_left"]:
        parts.append(
            "**Something may still be changed in the test setup.** When this report was written, "
            f"{len(content['changes_left'])} change(s) were not confirmed as undone."
        )
    started = datetime.fromtimestamp(case["started_at"], UTC).strftime("%Y-%m-%d %H:%M")
    parts.append(
        f"Started {started} (UTC). {content['requests']['used']} of at most "
        f"{content['requests']['limit']} requests were used. The time limit was "
        f"{content['minutes']:g} minutes. " + ai_used(content["ai"])
    )
    return parts


def ai_used(ai: dict[str, Any] | None) -> str:
    if ai is None:
        return "No AI was used."
    return (
        f"An AI agent worked on this case. It used {ai['steps']} of at most {ai['most_steps']} "
        f"steps, and ${ai['dollars']:.2f} of at most ${ai['most_dollars']:.2f}."
    )


def differences_words(numbers: list[int]) -> str:
    return f"difference {numbers[0]}" if len(numbers) == 1 else f"differences {and_list(numbers)}"


def next_steps(content: dict[str, Any]) -> list[str]:
    steps, left, found = [], content["not_explored"], verified(content)
    by_number = {each["number"]: each for each in content["differences"]}
    if content["changes_left"]:
        steps.append(
            f"First run `whodiffit restore {content['case']['id']}` and follow its steps. The "
            "target stays blocked until then."
        )
    if found:
        lines = []
        for number in found[0]["differences"]:
            each = by_number[number]
            lines += [
                f"{json.dumps(each['path'])}",
                f"  now:    {value_line(each, 'failing')}",
                f"  change: {value_line(each, 'working')}",
            ]
        fixed = [by_number[number] for number in found[0]["differences"]]
        in_order = "".join(
            f" Change differences {and_list(group)} in this order."
            for group in content["groups"]
            if set(group) <= set(found[0]["differences"])
        )
        steps += [
            f"Suggested fix: make this change in the failing setup.{in_order} It repaired that "
            "setup in both rounds.",
            block("\n".join(lines)),
        ]
        if any(each["fix_needs_new_credential"] for each in fixed):
            steps.append(
                "Then make a new credential for the failing setup. The repair was tested only with "
                "one that was made after the change."
            )
        for each in fixed:
            if each["changes_every_run"]:
                steps.append(
                    f"The value of difference {each['number']} changes on every run, so do not "
                    "copy it. Look at how the failing setup makes this value."
                )
        return steps
    if is_start_wrong(content):
        steps.append(
            "Send both requests by hand and compare the replies with the case folder. Correct the "
            "setups or the checks in `case.toml`, then start a new case."
        )
        return steps
    hints = []
    if content["case"]["state"] == "stopped":
        hints.append("Remove what stopped the case, and start a new one. A case never goes on.")
    if not is_start_confirmed(content):
        return [*steps, *hints]
    directions = {
        cause["id"]: {
            test["kind"]
            for test in content["tests"]
            if test["cause"] == cause["id"] and test["is_valid"]
        }
        for cause in content["causes"]
    }
    one_way = [
        cause["id"]
        for cause in content["causes"]
        if len(cause["worked_in"]) == 1 and len(directions[cause["id"]]) == 2
    ]
    if one_way:
        hints.append(
            f"Look at cause {', '.join(map(str, one_way))} first. Each worked in one direction "
            "only, so something may still be missing from it."
        )
    if left["not_testable"]:
        hints.append(
            f"Describe in `case.toml` how to change {listed(left['not_testable'])} in both setups, "
            "so that it can be tested."
        )
    stopped_sets = [
        test["differences"] for test in content["tests"] if test["state"] == "unfinished"
    ]
    if again := [each for each in left["manual_sets"] if each in stopped_sets]:
        hints.append(f"In a new case, finish the tests that did not finish: {listed(again)}.")
    if left["declined"]:
        hints.append(f"Allow the tests that you declined: {listed(left['declined'])}.")
    hints.append(
        "Look for something that neither setup file shows, such as an account setting at the "
        "provider. This is only a possibility. It was not tested."
    )
    return [*steps, bullets(hints)]


def starting_checks(content: dict[str, Any]) -> str:
    rows = []
    for test in content["tests"]:
        if test["kind"] == "start":
            expected = UNCHANGED[test["setup"]]
            readings = test["readings"].get("test", [])
            rows.append(
                [
                    test["setup"],
                    expected,
                    f"{readings.count(expected)} of {len(readings)}",
                    "did not finish"
                    if test["state"] != "finished"
                    else "yes"
                    if test["result"] == expected
                    else "no",
                ]
            )
    if not rows:
        return "The starting checks did not run."
    return table(["Setup", "Expected", "Replies as expected", "Confirmed"], rows)


def value_line(difference: dict[str, Any], role: str) -> str:
    # The name stands before the value, so that a secret is also recognised by its field name.
    value = difference[role]
    where = json.dumps(difference["path"])
    return f"{where} is left out" if value is None else f"{where} = {value}"


def difference_lines(differences: list[dict[str, Any]]) -> list[str]:
    who = {"automatic": "by whodiffit", "manual": "with your help", "not testable": "not described"}
    lines = []
    for each in differences:
        lines += [
            f"{each['number']}. working: {value_line(each, 'working')}",
            f"   failing: {value_line(each, 'failing')}",
            f"   how to change it: {who[each['change_in_working']]} in the working setup, "
            f"{who[each['change_in_failing']]} in the failing setup",
        ]
        if each["changes_every_run"]:
            lines.append("   it changes on every run")
    return lines or ["none"]


def what_was_tested(content: dict[str, Any]) -> list[str]:
    parts = []
    causes = sorted(content["causes"], key=lambda cause: LABELS.index(cause["label"]))
    if causes:
        rows = [
            [
                cause["id"],
                and_list(cause["differences"]),
                f"**{cause['label']}**",
                cause["reason"],
                ", ".join(map(str, cause["tests"])) or "none",
            ]
            for cause in causes
        ]
        parts += [
            "Each suspected cause, with its label. A label holds only under the conditions tested.",
            table(["Cause", "Differences", "Label", "What the tests showed", "Tests"], rows),
        ]
        if any(cause["label"] == "Ruled out" for cause in causes):
            parts.append(
                "The causes that are Ruled out turned out wrong, as exactly this change. Each can "
                "still be part of a larger cause."
            )
        parts += enough_for_one(causes)
    elif any(test["kind"] == "search" for test in content["tests"]):
        parts.append("The search found no cause to prove, only the results of the tests below.")
    else:
        parts.append("No cause was tested.")
    rows = [
        [
            test["id"],
            test["kind"] if test["round"] is None else f"{test['kind']}, round {test['round']}",
            test["setup"],
            ", ".join(map(str, test["differences"])) or "nothing",
            counted(test["readings"]),
            test["result"] or "none",
            validity(test),
        ]
        for test in content["tests"]
    ]
    names = ["Test", "Kind", "Setup", "Changed", "Replies", "Result", "Valid"]
    parts += [
        "Every test, in order. A repair test must give a pass, and a break test must give the "
        "target failure. A search test only points to what to prove, and proves nothing itself.",
        table(names, rows) if rows else "No test ran.",
    ]
    return parts


def part_from(database: Database, case_id: int, quote: dict[str, Any]) -> int | None:
    """At which character it starts, if its line is so long that it was saved in parts."""
    rows = database.select(
        "source_text",
        case_id=case_id,
        source_file=quote["source_file"],
        start_line=quote["start_line"],
    )
    return quote["start_position"] + 1 if len(rows) > 1 else None


def shown_report(saved: Hidden) -> str:
    """The saved report, checked again. The start or end of a block is never part of a secret."""
    parts = re.split(r"(?m)^(`{3,}(?:text)?)$", saved.text)
    return "".join(
        part if number % 2 else without_secrets(part) for number, part in enumerate(parts)
    )


def quotes_of(content: dict[str, Any]) -> list[str]:
    """Only quotes that code has compared with the saved copy of the file."""
    if content["ai"] is None:
        return []
    parts = ["## Evidence from your files"]
    for cause in content["causes"]:
        for quote in cause["quotes"]:
            first, last = quote["first_line"], quote["last_line"]
            lines = f"line {first}" if first == last else f"lines {first} to {last}"
            if quote["part_from"] is not None:
                lines = f"a part (from character {quote['part_from']}) of {lines}"
            parts += [
                f"For cause {cause['id']}, {lines} of this file:",
                block(quote["file"]),
                block(quote["text"]),
            ]
    if len(parts) == 1:
        return [*parts, "No text from your files was saved for a cause."]
    note = (
        "The text is really there. This does not show that it supports the cause, because the AI "
        "chose it."
    )
    return [parts[0], note, *parts[1:]]


def written_by_the_ai(content: dict[str, Any]) -> list[str]:
    ai = content["ai"]
    if ai is None:
        return []
    parts = [
        "## Written by the AI, not checked",
        "These are the words of the AI. They can be wrong and they prove nothing. What is proven "
        'stands only under "What was tested".',
    ]
    for cause in content["causes"]:
        for name, words in (
            ("reason_by_ai", "Why the AI suspected it"),
            ("fix_by_ai", "The fix that the AI suggested"),
        ):
            if cause[name] is not None:
                parts += [f"Cause {cause['id']}. {words}:", block(cause[name])]
    if ai["note"] is None:
        parts.append("The AI wrote no closing note.")
    else:
        parts += ["Its closing note:", block(ai["note"])]
    if ai["words_left_out"]:
        parts.append(f"The note was too long. Its last {ai['words_left_out']} words are left out.")
    if ai["problems"]:
        parts += ["Problems with its replies:", bullets(ai["problems"])]
    return parts


def enough_for_one(causes: list[dict[str, Any]]) -> list[str]:
    """What repairs the failure and what causes it can be two answers (docs/PRD.md section 5.1)."""
    parts = []
    for kind, does, does_not in (
        ("repair", "repair the failing setup", "cause the failure in the working one"),
        ("break", "cause the failure in the working setup", "repair the failing one"),
    ):
        found = [str(cause["id"]) for cause in causes if cause["worked_in"] == [kind]]
        if found:
            parts.append(
                f"Enough to {does}, but not shown to {does_not}: cause {', '.join(found)}. This "
                "rests on one round of tests, so it is weaker than Verified."
            )
    return parts


def counted(readings: dict[str, list[str]]) -> str:
    """Such as `before: 3 pass; changed: 3 target failure; after: 3 pass`."""
    names = {"before": "before", "test": "test", "after": "after"}
    parts = []
    for purpose, name in names.items():
        found = readings.get(purpose, [])
        counts = [f"{found.count(each)} {each}" for each in dict.fromkeys(found)]
        if counts:
            parts.append(f"{name}: {', '.join(counts)}")
    return "; ".join(parts) or "none"


def validity(test: dict[str, Any]) -> str:
    if test["state"] != "finished":
        return f"did not finish. {test['reason'] or ''}".strip()
    return "yes" if test["is_valid"] else f"no. {test['reason'] or ''}".strip()


def replies_of(content: dict[str, Any]) -> list[str]:
    parts = []
    for each in content["replies"]:
        parts.append(
            f"**{each['setup']} setup, {each['result']}** ({each['count']} like this, the first in "
            f"test {each['test']})"
        )
        shown = [f"request: {indented(each['request'])}"]
        if each["reply"] is not None:
            shown.append(f"reply: {indented(each['reply'])}")
        if each["error"] is not None:
            shown.append(f"problem: {each['error']}")
        parts.append(block("\n\n".join(shown)))
    return parts or ["No request was answered."]


def listed(sets: list[list[int]]) -> str:
    """Such as `1, 2 with 3`. In a long list, `1 with each of 2 to 9` stands for eight sets."""
    if len(sets) <= MOST_LISTED:
        return ", ".join(" with ".join(map(str, each)) for each in sets)
    # The first numbers of some sets, which are the same, and their last numbers, which are in a row
    runs: list[tuple[list[int], int, int]] = []
    for *first, last in sets:
        if runs and runs[-1][0] == first and runs[-1][2] == last - 1:
            runs[-1] = (first, runs[-1][1], last)
        else:
            runs.append((first, last, last))
    return ", ".join(
        " with ".join(map(str, [*first, start]))
        if start == end
        else " with ".join([*map(str, first), f"each of {start} to {end}"])
        for first, start, end in runs
    )


def not_covered(content: dict[str, Any]) -> list[str]:
    left = content["not_explored"]
    lines = [
        "Only the differences listed here can be tested. A cause that is in neither setup file "
        "cannot be found.",
        "Every result holds for these two setups at the time of the tests.",
    ]
    for name, words in (
        ("not_testable", "Could not be tested in both setups"),
        ("declined", "You declined a test of"),
        ("manual_sets", "Not tested, and needs a change made by you"),
        ("single_units", "Not tested alone"),
        ("pairs", "Not tested as a pair"),
    ):
        if left[name]:
            lines.append(f"{words}: {listed(left[name])}.")
    if left["larger_sets"]:
        lines.append("Larger combinations of differences were not all tried.")
    if content["left_out"]:
        lines.append(
            "Some text could not be hidden reliably, because it is damaged and has a secret in it. "
            "It was not saved. A name that ends in `:left-out` stands in its place. It was in:\n\n"
            + block("\n".join(content["left_out"]))
        )
    return lines

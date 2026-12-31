"""The status of a case and what stands beside it in the list (docs/DESIGN.md).

It only reads what is saved. Labels come from the saved causes, and are never worked out here.
"""

import json
from datetime import datetime
from http import HTTPStatus
from typing import Any

from whodiffit.db import Database
from whodiffit.redact import Hidden, check_saved, without_secrets
from whodiffit.runner.changes import leftovers
from whodiffit.runner.proof import HOPED, UNCHANGED, shown_by
from whodiffit.runner.runner import DRIFT
from whodiffit.web.words import Piece, Setting, named, settings_of

STATUSES = {
    "running": ("live", "Running"),
    "needs": ("bad", "Needs you"),
    "proven": ("ok", "Proven"),
    "open": ("warn", "Not proven"),
}
# How each reason to stop begins, and what the list says about it.
STOPPED = {
    DRIFT.partition("{")[0]: "Results changed",
    "The time limit": "Limit reached",
    "The request limit": "Limit reached",
    "There is not enough": "Limit reached",
    "There are not enough": "Limit reached",
    "The limit of agent steps": "Limit reached",
    "The next AI call might not fit": "Limit reached",
    "The user stopped": "Stopped by you",
    "The program crashed": "Program crashed",
    "The program had an error": "Program error",
    "The AI agent did not get the data": "AI had no data",
    "The AI provider failed": "AI provider failed",
    "The conversation is too long": "Limit reached",
}


def text_of(saved: Hidden | None) -> str:
    """Saved text, checked again for secrets."""
    return "" if saved is None else without_secrets(saved.text)


def moment(seconds: float) -> dict[str, str]:
    """In the time zone of this computer."""
    at = datetime.fromtimestamp(seconds).astimezone()
    return {"iso": at.isoformat(timespec="seconds"), "text": f"{at.day} {at:%b %Y, %H:%M}"}


# --- Replies


def rules_of(case: dict[str, Any], *only: str) -> dict[str, Any]:
    """All rules, or only these parts, because checking all of them for the list takes long."""
    if case["rules_json"] is None:
        return {}
    if not only:
        return json.loads(check_saved(case["rules_json"]))
    rules = json.loads(case["rules_json"].text)
    parts = {name: rules[name] for name in only if name in rules}
    return json.loads(check_saved(Hidden(json.dumps(parts))))


def failure_words(check: dict[str, Any]) -> str:
    """The status and the error code of the failure, such as `403 permission_missing`."""
    if check.get("timeout"):
        return "no reply"
    codes = [each for each in check.get("body", {}).values() if isinstance(each, str | int)]
    return " ".join(str(each) for each in [check.get("status"), *codes] if each is not None)


def status_words(status: int | None) -> str:
    """Such as `200 OK`. An API can send a number that has no name."""
    if status is None:
        return "no reply"
    known = status in HTTPStatus._value2member_map_
    return f"{status} {HTTPStatus(status).phrase}" if known else str(status)


# --- What is happening, and how it ended


def running_test(tests: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((test for test in tests if test["state"] == "running"), None)


def paths_in(database: Database, change_set: int | None) -> list[str]:
    members = database.select("change_set_members", change_set_id=change_set)
    rows = [database.select("differences", id=each["difference_id"])[0] for each in members]
    return [row["path"].text for row in rows]


def waits_for(
    database: Database, case: dict[str, Any], rules: dict[str, Any], tests: list[dict[str, Any]]
) -> str | None:
    """What a running case needs from the user, only if the saved rows show it.

    An answer is saved only once it is given. So a test that must be allowed, and has no answer
    yet, still waits for it.
    """
    test = running_test(tests)
    if test is None:
        is_ready = len(tests) == len(UNCHANGED) and {
            each["result"] for each in tests if each["kind"] == "start"
        } == set(UNCHANGED.values())
        if case["mode"] == "ai" and is_ready and not database.select("steps", case_id=case["id"]):
            return "answers"
        return None
    if test["kind"] == "start":
        return None
    changes_data = rules.get("created_item") or rules.get("disposable")
    if changes_data or not all(
        path.startswith("/request/") for path in paths_in(database, test["change_set_id"])
    ):
        if not database.select("approvals", test_id=test["id"]):
            return "approval"
    for change in database.select("changes", test_id=test["id"], made_by="user"):
        check = {"attempted": "confirm_applied", "undoing": "confirm_restored"}.get(change["state"])
        if check and not database.select("requests", change_id=change["id"], purpose=check):
            return "a step"
    return None


def one_way_kind(database: Database, cause: dict[str, Any]) -> str | None:
    """The only direction that worked, if both were tested."""
    shown = shown_by(database, cause["id"])
    worked = [kind for kind in HOPED if shown[kind] == HOPED[kind]]
    return worked[0] if len(worked) == 1 and None not in shown.values() else None


def why_not_proven(
    database: Database,
    case: dict[str, Any],
    tests: list[dict[str, Any]],
    causes: list[dict[str, Any]],
) -> str:
    """In a few words, for the list."""
    reason = without_secrets(case["stop_reason"] or "")
    if case["state"] == "stopped":
        if failed := start_problem(database, case, tests):
            return "Working setup failed" if failed == "working" else "Failure did not repeat"
        return next(
            (v for start, v in STOPPED.items() if reason.startswith(start)), "Stopped early"
        )
    if any(one_way_kind(database, cause) for cause in causes):
        return "One direction worked"
    if causes and all(cause["label"] == "Ruled out" for cause in causes):
        return "All ruled out"
    return "Not confirmed" if causes else "No cause found"


def start_problem(
    database: Database, case: dict[str, Any], tests: list[dict[str, Any]]
) -> str | None:
    """The setup that did not give its expected result at the start, the working one first."""
    roles = {row["id"]: row["role"] for row in database.select("setups", case_id=case["id"])}
    found = {
        roles[test["setup_id"]]: test["result"]
        for test in tests
        if test["kind"] == "start" and test["state"] == "finished"
    }
    return next(
        (role for role in UNCHANGED if found.get(role, UNCHANGED[role]) != UNCHANGED[role]), None
    )


def settings_in(database: Database, case_id: int) -> dict[int, Setting]:
    """By the row of the difference."""
    rows = database.select("differences", case_id=case_id)
    shown = settings_of([(without_secrets(row["path"].text), None, None) for row in rows])
    return {row["id"]: each for row, each in zip(rows, shown, strict=True)}


def status_of(
    database: Database, case: dict[str, Any], rules: dict[str, Any]
) -> tuple[str, list[Piece]]:
    """One of `STATUSES`, and the cause or the reason in a few words."""
    if case["state"] == "refused":
        return "open", [("muted", "Not started")]
    tests = database.select("tests", case_id=case["id"])
    causes = database.select("causes", case_id=case["id"])

    def settings(change_set: int) -> list[Setting]:
        all_of_them = settings_in(database, case["id"])
        members = database.select("change_set_members", change_set_id=change_set)
        return [all_of_them[each["difference_id"]] for each in members]

    if case["state"] == "running":
        if waiting := waits_for(database, case, rules, tests):
            return "needs", [("muted", f"Waiting for {'you' if waiting == 'a step' else waiting}")]
        test = running_test(tests)
        if test is None:
            return "running", [("muted", "Choosing the next test" if tests else "Starting")]
        if test["change_set_id"] is None:
            return "running", [("muted", "Checking both setups")]
        return "running", [("muted", "Testing "), *named(settings(test["change_set_id"]))]
    if leftovers(database, case["id"]):
        return "needs", [("muted", "Change not undone")]
    if proven := [cause for cause in causes if cause["label"] == "Verified"]:
        found = [settings(cause["change_set_id"]) for cause in proven]
        return "proven", named(min(found, key=len))
    return "open", [("muted", why_not_proven(database, case, tests, causes))]


def line_of(database: Database, case: dict[str, Any]) -> dict[str, Any]:
    """One row of the list, and one card of the board."""
    rules = rules_of(case, "failure", "created_item", "disposable")
    status, cause = status_of(database, case, rules)
    return {
        "id": case["id"],
        "name": text_of(case["name"]) or f"Case {case['id']}",
        "status": status,
        "error": failure_words(rules.get("failure", {})),
        "cause": cause,
        "when": moment(case["finished_at"] or case["started_at"]),
    }


def lines_of(database: Database | None) -> list[dict[str, Any]]:
    """Running cases first, then those that need the user, then the newest first."""
    if database is None:
        return []
    cases = database.select("cases")
    cases.sort(key=lambda case: (case["finished_at"] or case["started_at"], case["id"]))
    lines = [line_of(database, case) for case in reversed(cases)]
    first = {"running": 0, "needs": 1}
    return sorted(lines, key=lambda line: first.get(line["status"], 2))

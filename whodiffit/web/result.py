"""The first section of a case: its result, how far it is, or what the user must do.

Every sentence is our own, and none says that something is proven unless a label says so. The words
of the AI stand only under a heading that is marked with "(AI)" (docs/DESIGN.md).
"""

import json
from collections import Counter
from typing import Any

from whodiffit.redact import check_saved
from whodiffit.runner.proof import SETUP_OF, UNCHANGED
from whodiffit.runner.repeats import settled
from whodiffit.web.saved import OTHER, SETUP, Pieces, Saved, block, count, reply_words
from whodiffit.web.state import STATUSES, start_problem, why_not_proven
from whodiffit.web.words import (
    MOST_NAMED,
    Setting,
    both_ways,
    change_of,
    doing,
    in_text,
    named,
    one_way,
    plain,
    together,
)

UNTIL = "Nothing is proven until both directions hold in two rounds."


def cell(saved: Saved, test: dict[str, Any] | None, part: str) -> dict[str, str]:
    """One field of the proof table: before, during or after the change."""
    names = {"before": "Before", "test": "Changed", "after": "Undone"}
    empty = {"name": names[part], "is": "wait", "words": "", "reply": ""}
    if test is None:
        return empty | {"words": "Waiting" if saved.is_live else "Not tested"}
    readings = test["readings"].get(part, [])
    rule = saved.rules["repeat_rules"]["test" if part == "test" else "unchanged"]
    result = settled(readings, rule)
    if test["state"] == "running" and saved.is_live:
        now = phase_of(saved, test)
        if part == now:
            return empty | {"is": "now", "words": "Testing now"}
        if list(names).index(part) > list(names).index(now):
            return empty | {"words": "Waiting"}
    if result in ("pass", "target failure"):
        sent = next(
            r for r in saved.sent[test["id"]] if (r["purpose"], r["result"]) == (part, result)
        )
        return {
            "name": names[part],
            "is": "works" if result == "pass" else "fails",
            "words": "Works" if result == "pass" else "Fails",
            "reply": reply_words(saved, sent),
        }
    if not readings:
        return empty | {"words": "Not tested"}
    return empty | {"words": "Unclear" if result == "unclear" else "Did not finish"}


def phase_of(saved: Saved, test: dict[str, Any]) -> str:
    """Which part of a running test is being sent now."""
    seen = {request["purpose"] for request in saved.sent.get(test["id"], [])}
    if seen & {"undo", "confirm_restored", "after"}:
        return "after"
    before = settled(test["readings"].get("before", []), saved.rules["repeat_rules"]["unchanged"])
    return "before" if before is None else "test"


def proof_of(saved: Saved, cause: dict[str, Any]) -> list[dict[str, Any]]:
    """Both directions of a cause, each with its newest round."""
    rows = []
    for kind, role in SETUP_OF.items():
        tests = [each for each in saved.tests_of(cause) if each["kind"] == kind]
        finished = [each for each in tests if each["state"] == "finished"]
        running = [each for each in tests if each["state"] == "running"]
        valid = [each for each in finished if each["is_valid"]]
        test = (running or valid[-1:] or finished[-1:] or tests or [None])[0]
        change = change_of(saved.of(cause["differences"]), OTHER[role])
        rows.append(
            {
                "setup": SETUP[role],
                "change": change,
                "cells": [cell(saved, test, part) for part in ("before", "test", "after")],
            }
        )
    return rows


def requests_each(tests: list[dict[str, Any]]) -> str:
    """Such as `, 3 of 3 requests each`, if every test counted the same."""
    found = {
        (test["readings"].get("test", []).count(test["result"]), len(test["readings"]["test"]))
        for test in tests
    }
    if len(found) != 1:
        return ""
    ((good, all_of_them),) = found
    return f", {good} of {all_of_them} requests each"


def changes_block(saved: Saved) -> dict:
    changes = [
        change
        for test in saved.tests
        for change in saved.database.select("changes", test_id=test["id"])
    ]
    if changes:
        return block("Test changes", "All undone and checked.")
    if any(test["differences"] for test in saved.tests):
        return block(
            "Test changes", "Only the test requests were changed, so nothing had to be undone."
        )
    return block("Test changes", "None were made.")


def first_section(saved: Saved) -> dict[str, Any]:
    """The sentence at the top, what stands under it, and the proof or what to do."""
    found = {"slug": "result", "title": "Result", "proof": [], "blocks": []}
    found["stages"] = stages_of(saved)
    if saved.is_live:
        found |= {"slug": "progress", "title": "Progress"}
        found |= waiting_section(saved) if saved.waiting else running_section(saved)
        return found
    if saved.left:
        return found | leftover_section(saved)
    if verified := saved.verified():
        return found | proven_section(saved, verified[0])
    return found | open_section(saved)


def proven_section(saved: Saved, cause: dict[str, Any]) -> dict[str, Any]:
    settings = saved.of(cause["differences"])
    each = requests_each(saved.tests_of(cause))
    label = "Verified" if len(settings) == 1 else "Verified together"
    under = [f"{label}: both results held in two rounds{each}."]
    if cause["smaller_sets"] == "not known":
        under.append("It may not be the smallest cause.")
    if saved.case["state"] == "stopped":
        under.append(f"The case then stopped early. {stop_reason(saved)}")
    numbers = [d for d in saved.content["differences"] if d["number"] in cause["differences"]]
    lines: list[Pieces | str] = []
    if cause["fix_by_ai"]:
        lines.append(cause["fix_by_ai"])
    else:
        lines.append([("text", "In the failing setup: "), *change_of(settings, "working")])
    if any(each["changes_every_run"] for each in numbers):
        lines.append("A value here changes on every run, so do not copy it. See how it is made.")
    if any(each["fix_needs_new_credential"] for each in numbers):
        lines.append("Then make a new credential for the failing setup.")
    return {
        "claim": both_ways(settings),
        "under": " ".join(under),
        "proof": proof_of(saved, cause),
        "blocks": [
            block("Suggested fix", *lines, by_ai=bool(cause["fix_by_ai"])),
            changes_block(saved),
        ],
    }


def stop_reason(saved: Saved) -> str:
    return saved.content["case"]["stop_reason"] or ""


def open_section(saved: Saved) -> dict[str, Any]:
    """Nothing is proven. It never says that another cause must exist."""
    causes, tests = saved.content["causes"], saved.database.select("tests", case_id=saved.id)
    claim, under, proof = "No cause is proven.", "", []
    next_step: list[Pieces | str] = []
    partly = next((cause for cause in causes if saved.one_way(cause)), None)
    if saved.case["state"] == "stopped":
        reason = stop_reason(saved)
        short = why_not_proven(saved.database, saved.case, tests, [])
        claim = {
            "Working setup failed": "The working setup did not work, so testing stopped.",
            "Failure did not repeat": "The failure did not repeat, so testing stopped.",
            "Results changed": "A setup changed during the tests, so testing stopped.",
            "Limit reached": "A limit was reached before a cause was proven.",
            "Stopped by you": "You stopped this case before a cause was proven.",
            "Program crashed": "The program ended before a cause was proven.",
        }.get(short, "Testing stopped before a cause was proven.")
        under = reason
        next_step = ["Remove what stopped the case, then start a new one. A case never goes on."]
        if failed := start_problem(saved.database, saved.case, tests):
            under = f"{start_counts(saved, failed)} No setting was changed."
            next_step = [
                "Run the case again when the failure is steady."
                if failed == "failing"
                else "Send both requests by hand and compare the replies with the case folder.",
                "If the setups or the checks in case.toml are wrong, correct them first.",
            ]
        elif short == "Limit reached":
            next_step = ["Raise this limit in case.toml, then start a new case."]
        elif short == "Stopped by you":
            next_step = ["Start a new case when you are ready. A case never goes on."]
    if partly is not None:
        kind, settings = saved.one_way(partly), saved.of(partly["differences"])
        proof = proof_of(saved, partly)
        if saved.case["state"] != "stopped":
            claim = one_way(settings, kind)
            under = "Unconfirmed: only one direction worked, so this is not proof."
            next_step = ["Look at this cause first. Something may still be missing from it."]
    elif saved.case["state"] != "stopped":
        if not causes:
            under = "None of the changes that were tested gave a cause to prove."
        elif all(cause["label"] == "Ruled out" for cause in causes):
            claim = "None of the suspected causes had an effect."
            under = "Each was tested in both directions. This does not show what the cause is."
        else:
            under = next(c["reason"] for c in causes if c["label"] not in (None, "Ruled out"))
    if saved.case["state"] != "stopped":
        next_step += hints(saved)
    return {
        "claim": claim,
        "under": under,
        "proof": proof,
        "blocks": [block("Next step", *next_step), changes_block(saved)],
    }


def hints(saved: Saved) -> list[Pieces | str]:
    left = saved.content["not_explored"]
    if left["declined"]:
        return ["Allow the tests that you declined, in a new case."]
    if left["not_testable"]:
        numbers = [number for unit in left["not_testable"] for number in unit]
        return [
            [
                ("text", "Describe in case.toml how to change "),
                *listed(saved.of(numbers)),
                ("text", " in both setups, so that it can be tested."),
            ]
        ]
    return [
        "Look for something that neither setup file shows, such as an account setting at the "
        "provider. This is only a possibility. It was not tested."
    ]


def listed(settings: list[Setting]) -> Pieces:
    pieces: Pieces = []
    for setting in settings[:MOST_NAMED]:
        pieces += [("text", ", ")] * bool(pieces) + [("code", setting.name)]
    if len(settings) > MOST_NAMED:
        pieces.append(("text", f" and {len(settings) - MOST_NAMED} more"))
    return pieces


def start_counts(saved: Saved, role: str) -> str:
    """Such as `The failing setup failed in 5 of 8 starting requests.`"""
    (test,) = [t for t in saved.tests if (t["kind"], t["setup"]) == ("start", role)]
    readings = test["readings"].get("test", [])
    good = readings.count(UNCHANGED[role])
    verb = "worked" if role == "working" else "gave this failure"
    return f"The {role} setup {verb} in {good} of {len(readings)} starting requests."


def leftover_section(saved: Saved) -> dict[str, Any]:
    """What the user must put back, in the order in which `whodiffit restore` names it."""
    found = [put_back(saved, change) for change in saved.left]
    claim = found[0][0]
    under = (
        "whodiffit changed it for a test, and could not confirm that it is back. The test target "
        "stays blocked until then."
    )
    if len(found) > 1:
        claim = f"Put {len(found)} changes back in your test setup."
        under = "They were made for a test, and it is not confirmed that they are back."
    if verified := saved.verified():
        name = plain(named(saved.of(verified[0]["differences"])))
        under += f" This does not change the result of the tests: {name} is Verified."
    return {
        "slug": "what-to-do",
        "title": "What to do",
        "claim": claim,
        "under": under,
        "blocks": [
            block("1. Change it back yourself", *(line for _, line in found)),
            block("2. Let whodiffit check it", command=f"whodiffit restore {saved.id}"),
        ],
    }


def put_back(saved: Saved, change: dict[str, Any]) -> tuple[str, Pieces]:
    """As a sentence, and as a line of the list."""
    role = json.loads(check_saved(change["undo_steps"]))["setup"]
    if change["kind"] == "created_item":
        sentence = f"Remove the test item from the {role} setup."
        return sentence, [("text", sentence)]
    setting = saved.settings[saved.number_of[change["difference_id"]]]
    original, changed = setting.value(role), setting.value(OTHER[role])
    line: Pieces = [("code", setting.name)]
    if original is None:
        return (
            f"Remove {setting.short} from the {role} setup.",
            [*line, ("text", ". It was not there before.")],
        )
    if changed is None:
        return f"Add {setting.short} to the {role} setup again.", [
            *line,
            ("text", ". It was there."),
        ]
    return (
        f"Set {setting.short} back to {in_text(setting, role)} in the {role} setup.",
        [*line, ("text", " from "), ("code", changed), ("text", " to "), ("code", original)],
    )


# --- While it runs


def stages_of(saved: Saved) -> list[dict[str, str]]:
    """How far a case is, in four stages. Nobody knows how many causes are left to test."""
    started = {t["setup"]: t["result"] for t in saved.tests if t["kind"] == "start"}
    labels = Counter(saved.label(cause) for cause in saved.content["causes"])
    searches = sum(test["kind"] == "search" for test in saved.tests)
    now = 2
    if not saved.is_live:
        now = 4
    elif started != UNCHANGED:
        now = 0
    elif saved.case["mode"] == "ai" and not labels and not searches:
        now = 1  # the agent reads and compares first
    tested = [
        f"{labels[name]} {name.lower()}"
        for name in ("Verified", "Ruled out", "Unconfirmed", "Testing", "Needs you")
        if labels[name]
    ]
    if searches and not tested:
        tested = [count(searches, "search test")]
    facts = {
        "Check setups": "Both as expected" if started == UNCHANGED else "",
        "Compare": count(len(saved.settings), "difference") if now else "",
        "Test causes": ", ".join(tested),
        "Result": "Not yet" if saved.is_live else STATUSES[saved.status][1],
    }
    return [
        {"name": name, "fact": fact, "is": "done" if n < now else "now" if n == now else ""}
        for n, (name, fact) in enumerate(facts.items())
    ]


def running_section(saved: Saved) -> dict[str, Any]:
    """What happens now. One direction that worked is never shown as a result."""
    test, proven = saved.running, saved.verified()
    known = "A cause is already Verified. whodiffit looks if a smaller one is enough."
    under = known if proven else "Nothing is proven yet."
    if test is None:
        by_ai = saved.case["mode"] == "ai" and saved.database.select("steps", case_id=saved.id)
        claim = "The AI agent is choosing the next step." if by_ai else "Choosing the next test."
        if not saved.tests:
            claim = "Starting the case."
        return {"claim": claim, "under": under}
    settings, role = saved.of(test["differences"]), test["setup"]
    if test["kind"] == "start":
        return {
            "claim": f"Checking the {role} setup.",
            "under": "First, both setups must give their expected results.",
        }
    if test["kind"] == "search":
        return {
            "claim": f"Searching: testing {together(settings)} in the {role} setup.",
            "under": under if proven else "A search only points to what to prove. " + under,
        }
    (cause,) = [each for each in saved.content["causes"] if each["id"] == test["cause"]]
    claim = f"Testing {together(settings)} in the {role} setup."
    if test["kind"] == "break":
        claim = f"Testing the opposite change in the {role} setup."
        repair = [t for t in saved.tests_of(cause) if t["kind"] == "repair"][-1]
        did = "fixed" if repair["result"] == "pass" else "did not fix"
        if not proven:
            under = f"{doing(settings, 'working')} {did} the failing setup. {UNTIL}"
    elif not proven:
        under = UNTIL
    if test["round"] == 2:
        under = f"Round 2 of 2. {under}"
    return {"claim": claim, "under": under, "proof": proof_of(saved, cause)}


def waiting_section(saved: Saved) -> dict[str, Any]:
    section = {"title": "What to do"}  # it keeps its address, because it can change at any moment
    while_you_wait = block(
        "While you wait",
        "This page updates by itself. Waiting counts towards the time limit.",
    )
    if saved.waiting == "answers":
        return section | {
            "claim": "Answer the questions in the terminal.",
            "under": "whodiffit asks what the AI may read. It sends nothing to the AI until then.",
            "blocks": [while_you_wait],
        }
    settings, role = saved.of(saved.running["differences"]), saved.running["setup"]
    changed: list[Pieces | str] = []
    for each in settings[:MOST_NAMED]:
        pieces: Pieces = [("code", each.name), ("text", f" in the {role} setup, from ")]
        for value, then in ((each.value(role), " to "), (each.value(OTHER[role]), ".")):
            pieces += [("muted", "missing") if value is None else ("code", value), ("text", then)]
        changed.append(pieces)
    if len(settings) > MOST_NAMED:
        changed.append(f"And {len(settings) - MOST_NAMED} more settings.")
    if not settings:
        changed.append(f"None. The tested request itself can change data in the {role} setup.")
    if saved.waiting == "a step":
        claim = "Do the next step in the terminal."
        under = "whodiffit asked you to change something in the test setup, and waits for you."
    else:
        claim = "Approve or decline the next test in the terminal."
        under = "This test can change data. whodiffit sends nothing until you answer."
        if settings:
            under = f"whodiffit wants to change {together(settings)}. It waits for your answer."
            changed.append("whodiffit undoes it after the test.")
    return section | {
        "claim": claim,
        "under": under,
        "blocks": [block("The change", *changed), while_you_wait],
    }

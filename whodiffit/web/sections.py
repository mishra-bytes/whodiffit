"""The other sections of a case, and the report that can be copied (docs/DESIGN.md)."""

import json
from itertools import zip_longest
from typing import Any

from whodiffit.case import ROLES
from whodiffit.redact import check_saved, has_hidden_value
from whodiffit.runner.proof import HOPED
from whodiffit.runner.runner import DECLINED
from whodiffit.web.result import first_section
from whodiffit.web.saved import (
    BY_AI,
    OTHER,
    SETUP,
    STATE,
    Pieces,
    Saved,
    clock,
    count,
    reply_words,
)
from whodiffit.web.state import STATUSES, moment, status_of, text_of
from whodiffit.web.words import Piece, change_of, copied_change, named, names_of

ORDER = list(STATE)
# How each approval of the AI's data begins, and what it allows in short.
MAY_READ = {
    "both setups": "setups",
    "the test results": "test results",
    "these log files": "logs",
    "these documents": "docs",
    "past case ": "past cases",
}
MOST_SIMILAR = 5


def page_of(saved: Saved, has_report: bool) -> dict[str, Any]:
    """All that the page shows. The script gets exactly the same while the case runs."""
    case, content = saved.case, saved.content
    kind, word = STATUSES[saved.status]
    name, first, steps = text_of(case["name"]), first_section(saved), steps_of(saved)
    similar = similar_cases(saved)
    prefix = f"{word}: " if saved.status in ("running", "needs") else ""
    sections = [  # one without a number is always there
        (first["slug"], first["title"], None),
        ("differences", "Differences", len(content["differences"])),
        ("causes", "Causes", len(content["causes"])),
        ("tests", "Tests", len(content["tests"])),
        ("steps", "Steps", len(steps)),
        ("setups", "Setups", len(ROLES)),
        ("similar-cases", "Similar cases", len(similar)),
        ("limits-and-approvals", "Limits and approvals", None),
        *([("full-report", "Full report", None)] if has_report else []),
    ]
    return {
        "id": saved.id,
        "name": name,
        "tab": f"{prefix}{name}",
        "is_live": saved.is_live,
        "status": [kind, word],
        "when": moment(case["finished_at"] or case["started_at"]),
        "clock": saved.seconds() if saved.is_live else "stop",
        "used": used_of(saved),
        "sections": [{"slug": a, "title": b, "count": c} for a, b, c in sections],
        "first": first,
        "tables": {
            "differences": differences_table(saved),
            "causes": causes_table(saved),
            "tests": tests_table(saved),
            "setups": setups_table(saved),
        },
        "steps": steps,
        "checks": checks_of(saved),
        "similar": similar,
        "approvals": approvals_of(saved),
        "report": copied_report(saved, first),
    }


# --- Tables. The first cell of each row is its heading.


def table(columns: list[Pieces | str], rows: list[list[Pieces]]) -> dict[str, Any]:
    return {"columns": columns, "rows": rows}


def state(label: str | None, sub: str = "") -> Pieces:
    name = label or "Not labelled yet"
    pieces: Pieces = [(STATE.get(name, "none"), name)]
    return [*pieces, ("sub", sub)] if sub else pieces


def value_piece(value: str | None) -> Pieces:
    return [("muted", "missing")] if value is None else [("code", value)]


def in_short(saved: Saved, cause: dict[str, Any]) -> str:
    """What the tests showed about a cause, in a few of our own words."""
    label, tests = saved.label(cause), saved.tests_of(cause)
    if label in (None, "Testing", "Needs you"):
        return ""
    if label == "Verified":
        return "Fixes the failing setup and breaks the working one"
    if label == "Ruled out":
        return "No effect in either direction"
    if label == "Not testable":
        return "case.toml does not say how to change it"
    if any(test["reason"] == DECLINED for test in tests):
        return "You declined its test"
    if kind := saved.one_way(cause):
        if kind == "repair":
            return "Fixes the failing setup, but does not break the working one"
        return "Breaks the working setup, but does not fix the failing one"
    if not tests:
        return "The case ended before its test"
    if any(test["state"] != "finished" for test in tests):
        return "The test did not finish"
    if any(test["round"] == 2 for test in tests):
        return "The two rounds did not agree"
    return "The tests gave no clear result"


def by_label(saved: Saved, causes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(causes, key=lambda cause: (order_of(saved.label(cause)), cause["id"]))


def order_of(label: str | None) -> int:
    return ORDER.index(label) if label in ORDER else len(ORDER)


def result_of(saved: Saved, difference: dict[str, Any]) -> tuple[str, str]:
    """The label of exactly this one difference, and a few words. Else why it has none."""
    number = difference["number"]
    causes = saved.content["causes"]
    if alone := [cause for cause in causes if cause["differences"] == [number]]:
        return saved.label(alone[0]) or "Not tested", in_short(saved, alone[0])
    if difference["change_in_working"] == difference["change_in_failing"] == "not testable":
        return "Not testable", ""
    if any(number in test["differences"] and test["is_valid"] for test in saved.tests):
        return "Not tested", "Only tested together with others"
    return "Not tested", "Changes on every run" if difference["changes_every_run"] else ""


def in_order(saved: Saved) -> list[tuple[dict[str, Any], str, str]]:
    """Every difference with its result: the proven first, then the tested, then the rest."""
    found = [(each, *result_of(saved, each)) for each in saved.content["differences"]]
    return sorted(found, key=lambda one: (order_of(one[1]), not one[2], one[0]["number"]))


def differences_table(saved: Saved) -> dict[str, Any]:
    grouped = {number for group in saved.content["groups"] for number in group}
    rows = [
        [named(saved.of(cause["differences"])), [("muted", "As below")], [("muted", "As below")],
         state(saved.label(cause), in_short(saved, cause))]
        for cause in by_label(saved, saved.content["causes"])
        if len(cause["differences"]) > 1
    ]  # fmt: skip
    for difference, label, words in in_order(saved):
        setting = saved.settings[difference["number"]]
        name: Pieces = [("code", setting.name)]
        if difference["number"] in grouped:
            name += [("text", " "), ("tag", "Change together")]
        values = [value_piece(setting.value(role)) for role in ROLES]
        rows.append([name, *values, state(label, words)])
    return table(["Setting", *(SETUP[role] for role in ROLES), "Result"], rows)


def causes_table(saved: Saved) -> dict[str, Any]:
    causes = by_label(saved, saved.content["causes"])
    has_ai = any(cause["reason_by_ai"] for cause in causes)
    rows = []
    for cause in causes:
        row = [named(saved.of(cause["differences"])), state(saved.label(cause))]
        row.append([("text", cause["reason"] or "Its tests have not finished.")])
        if has_ai:
            why = cause["reason_by_ai"]
            row.append([("text", why)] if why else [("muted", "Found by the search, not the AI")])
        rows.append(row)
    names = ["Suspected cause", "Result", "What the tests showed"]
    return table([*names, "Why it was suspected (AI)"] if has_ai else names, rows)


def tests_table(saved: Saved) -> dict[str, Any]:
    """In the order in which they ran. While the case runs, the newest first."""
    rows = []
    for test in reversed(saved.tests) if saved.is_live else saved.tests:
        kind = test["kind"].capitalize()
        name = kind if test["round"] is None else f"{kind}, round {test['round']}"
        settings = saved.of(test["differences"])
        change = change_of(settings, OTHER[test["setup"]]) if settings else [("muted", "None")]
        sent = str(len(saved.sent.get(test["id"], [])))
        rows.append(
            [
                [("text", name)],
                [("text", SETUP[test["setup"]])],
                change,
                test_result(saved, test),
                [("text", f"{sent} so far" if test["state"] == "running" else sent)],
            ]
        )
    return table(["Test", "Setup", "Change", "Result", "Requests"], rows)


def test_result(saved: Saved, test: dict[str, Any]) -> Pieces:
    if test["state"] == "running":
        return state("Needs you" if saved.waiting else "Testing")
    if test["reason"] == DECLINED:
        return [("text", "You declined it")]
    if test["state"] != "finished":
        return [("text", "Did not finish"), ("sub", test["reason"] or "")]
    if test["result"] == "unclear":
        words = "Unclear"
    elif test["kind"] == "start":
        words = "Works" if test["result"] == "pass" else "Fails"
    elif test["setup"] == "failing":
        words = "Now works" if test["result"] == "pass" else "Still fails"
    else:
        words = "Still works" if test["result"] == "pass" else "Now fails"
    if test["is_valid"]:
        return [("text", words)]
    return [("text", f"{words}, but not valid"), ("sub", test["reason"] or "")]


# --- Steps


def step(
    icon: str, title: Pieces, text: str = "", time: str = "", quotes: list | None = None
) -> dict[str, Any]:
    return {"icon": icon, "title": title, "text": text, "time": time, "quotes": quotes or []}


def titled(words: str, saved: Saved, cause: dict[str, Any]) -> Pieces:
    names = "".join(text for _, text in named(saved.of(cause["differences"])))
    return [("strong", f"{words} {names}")]


def steps_of(saved: Saved) -> list[dict[str, Any]]:
    """What was done, from the saved rows. While the case runs, the newest first."""
    steps = []
    checked = [t for t in saved.tests if t["kind"] == "start" and t["state"] == "finished"]
    if checked:
        words = {"pass": "works", "target failure": "fails as described"}
        text = " ".join(
            f"The {test['setup']} setup {words.get(test['result'], 'gives unclear results')}."
            for test in checked
        )
        title: Pieces = [("strong", "Checked both setups")]
        steps.append(step("test", title, text, saved.time_of(checked[-1])))
    told: set[int | str] = set()  # the causes, and the search, that a step has told
    steps += agent_steps(saved, told)
    steps += tested_steps(saved, told, is_end=True)
    if saved.case["state"] == "stopped":
        why = saved.content["case"]["stop_reason"] or ""
        steps.append(step("test", [("strong", "The case stopped early")], why))
    if saved.running and not saved.waiting:
        test = saved.running
        names = "".join(text for _, text in named(saved.of(test["differences"])))
        words = f"Testing {names}" if names else "Checking"
        steps.append(step("test", [("strong", f"{words} in the {test['setup']} setup")], "", "Now"))
    return steps[::-1] if saved.is_live else steps


def tested_steps(saved: Saved, told: set[int | str], is_end: bool = False) -> list[dict[str, Any]]:
    """The search and what it found. At the end, every cause that no step has told yet."""
    steps = []
    searches = [t for t in saved.tests if t["kind"] == "search" and t["state"] == "finished"]
    if searches and "search" not in told:
        told.add("search")
        text = f"{count(len(searches), 'quick test')} to find what to prove. They prove nothing."
        steps.append(
            step("test", [("strong", "Searched for the cause")], text, saved.time_of(searches[-1]))
        )
    for cause in saved.content["causes"]:
        is_due = is_end or cause["suggested_by"] == "search"
        if is_due and cause["id"] not in told and cause["label"] and saved.tests_of(cause):
            told.add(cause["id"])
            steps.append(outcome(saved, cause))
    return steps


def outcome(saved: Saved, cause: dict[str, Any]) -> dict[str, Any]:
    words = {
        "Verified": ("Verified", "The repair and break tests held in two rounds."),
        "Ruled out": (
            "Ruled out",
            "The failing setup still failed, and the working one still worked.",
        ),
    }.get(cause["label"], ("Tested", cause["reason"]))
    last = saved.tests_of(cause)[-1]
    return step("test", titled(words[0], saved, cause), words[1], saved.time_of(last))


def agent_steps(saved: Saved, told: set[int | str]) -> list[dict[str, Any]]:
    """What the AI did, one step for each of its replies. Its words are marked."""
    steps = []
    rows = saved.database.select("steps", case_id=saved.id)
    for row, after in zip_longest(rows, rows[1:]):
        if row["kind"] != "reply":
            continue
        if row["content_json"] is None:
            if not saved.is_live:
                steps.append(step("ai", [("strong", "The program ended before the AI answered")]))
            continue
        content = json.loads(check_saved(row["content_json"]))
        if "problem" in content:
            title: Pieces = [("strong", "The AI gave no answer that could be used")]
            steps.append(step("ai", title, content["problem"]))
        elif not content["calls"]:
            if content["text"]:
                what = "Wrote a closing note" if content["is_closing_note"] else "Wrote a message"
                steps.append(step("ai", [("strong", what), *BY_AI], content["text"]))
        else:
            answer = answer_to(after)
            steps += call_steps(saved, content["calls"][0], answer, told)
    return steps


def answer_to(row: dict[str, Any] | None) -> dict[str, Any]:
    if row is None or row["kind"] != "result" or row["content_json"] is None:
        return {}
    answers = json.loads(check_saved(row["content_json"])).get("answers") or [{}]
    return answers[0].get("result") or {}


def call_steps(
    saved: Saved, call: dict[str, Any], answer: dict[str, Any], told: set[int | str]
) -> list[dict[str, Any]]:
    given = call["arguments"] if isinstance(call["arguments"], dict) else {}
    why = given.get("why") if isinstance(given.get("why"), str) else ""
    if "error" in answer:
        title: Pieces = [("strong", "whodiffit refused what the AI asked for")]
        return [step("ai", title, str(answer["error"]))]
    causes = {f"C{cause['id']}": cause for cause in saved.content["causes"]}
    if call["tool"] == "suggest_cause" and answer.get("cause") in causes:
        cause = causes[answer["cause"]]
        quotes = [{"text": quote["text"], "place": place_of(quote)} for quote in cause["quotes"]]
        title = [*titled("Suspected", saved, cause), *BY_AI]
        return [step("ai", title, cause["reason_by_ai"] or why, quotes=quotes)]
    if call["tool"] == "run_test":
        if not answer:
            return []  # it runs now
        if given.get("action") == "search":
            return tested_steps(saved, told)
        cause = causes.get(given.get("cause"))
        if cause is None or cause["id"] in told or not cause["label"]:
            return []
        told.add(cause["id"])
        return [outcome(saved, cause), *tested_steps(saved, told)]
    titles = {
        "compare_setups": "Compared the two setups",
        "search_evidence": "Searched the files",
        "find_past_cases": "Looked at similar past cases",
    }
    return [step("ai", [("strong", titles.get(call["tool"], "Asked for a tool")), *BY_AI], why)]


def place_of(quote: dict[str, Any]) -> str:
    """Such as `logs/sync.log, lines 2 to 4`."""
    first, last = quote["first_line"], quote["last_line"]
    lines = f"line {first}" if first == last else f"lines {first} to {last}"
    if quote["part_from"] is not None:
        lines = f"a part of {lines}, from character {quote['part_from']}"
    return f"{quote['file']}, {lines}"


# --- Setups, similar cases, limits and approvals


def setups_table(saved: Saved) -> dict[str, Any]:
    names = {}
    for row in saved.database.select("approvals", case_id=saved.id, kind="access"):
        if row["scope_json"] is not None:
            names = json.loads(check_saved(row["scope_json"]))
    rows: list[list[Pieces]] = [
        [[("text", "Result at the start")], *(start_words(saved, role) for role in ROLES)]
    ]
    targets = saved.rules["targets"]
    places = []
    for role in ROLES:
        place: Pieces = [("code", targets[role]["address"].partition("://")[2])]
        if customer := targets[role].get("customer"):
            place += [("text", ", customer "), ("code", customer)]
        places.append(place)
    rows.append([[("text", "Test target")], *places])
    credentials = [names.get(role, {}).get("credential_name") for role in ROLES]
    if all(credentials):
        rows.append([[("text", "Credential")], *([("code", name)] for name in credentials)])
    return table(["Setup", *(SETUP[role] for role in ROLES)], rows)


def start_words(saved: Saved, role: str) -> Pieces:
    test = next((t for t in saved.tests if (t["kind"], t["setup"]) == ("start", role)), None)
    if test is None:
        return [("muted", "Not checked yet" if saved.is_live else "Not checked")]
    if test["state"] == "running":
        return state("Testing")
    readings = test["readings"].get("test", [])
    if test["result"] not in ("pass", "target failure"):
        worked = f"{readings.count('pass')} of {len(readings)} worked"
        return [("muted", f"Unclear, {worked}" if readings else "Did not finish")]
    is_pass = test["result"] == "pass"
    reply = next(r for r in saved.sent[test["id"]] if r["result"] == test["result"])
    pieces: Pieces = [("works", "Works") if is_pass else ("fails", "Fails")]
    return [*pieces, ("text", " "), ("code", reply_words(saved, reply))]


def checks_of(saved: Saved) -> list[dict[str, Any]]:
    return [
        {"name": "Request", "words": [("code", text_of(saved.case["endpoint"]))]},
        {"name": "Counts as working", "words": check_words(saved.rules["pass"])},
        {"name": "Counts as this failure", "words": check_words(saved.rules["failure"])},
    ]


def check_words(check: dict[str, Any]) -> Pieces:
    if check["timeout"]:
        return [("text", "No reply in time")]
    parts = [f"{'.'.join(names_of(path))} = {json.dumps(value, ensure_ascii=False)}"
             for path, value in check["body"].items()]  # fmt: skip
    parts += [".".join(names_of(path)) for path in check["exists"]]
    pieces: list[Piece] = [] if check["status"] is None else [("code", str(check["status"]))]
    for part in parts:
        pieces += [("text", " and " if ("text", " with ") in pieces else " with "), ("code", part)]
    return pieces


def similar_cases(saved: Saved) -> list[dict[str, Any]]:
    """The newest finished cases with exactly the same API, endpoint and failure."""

    def key(case: dict[str, Any]) -> list[Any]:
        texts = [case[name] for name in ("api", "endpoint", "failure_code")]
        return [case["failure_status"], *(None if each is None else each.text for each in texts)]

    own = key(saved.case)
    if any(isinstance(each, str) and has_hidden_value(each) for each in own):
        return []  # the same name can stand for another value there
    found = [
        case
        for case in saved.database.select("cases", state="finished")
        if case["id"] != saved.id and key(case) == own
    ]
    found.sort(key=lambda case: (case["finished_at"], case["id"]), reverse=True)
    shown = []
    for case in found[:MOST_SIMILAR]:
        status, cause = status_of(saved.database, case, {})
        words = "Same endpoint and error. No cause was proven."
        shown.append(
            {
                "id": case["id"],
                "name": text_of(case["name"]),
                "words": [("text", "Same endpoint and error. Its proven cause was "), *cause,
                          ("text", ".")] if status == "proven" else [("text", words)],
            }
        )  # fmt: skip
    return shown


def used_of(saved: Saved) -> list[dict[str, str]]:
    """What the case used, each beside its own limit."""
    requests, ai = saved.content["requests"], saved.content["ai"]
    used = [
        ("Time", clock(saved.seconds()), f"of {saved.content['minutes']:g} min"),
        ("Requests", str(requests["used"]), f"of {requests['limit']}"),
    ]
    if ai is not None:
        used.append(("AI cost", f"${ai['dollars']:.3f}", f"of ${ai['most_dollars']:g}"))
        used.append(("Agent steps", str(ai["steps"]), f"of {ai['most_steps']}"))
    return [{"name": name, "used": value, "limit": limit} for name, value, limit in used]


def approvals_of(saved: Saved) -> list[dict[str, Any]]:
    rows = saved.database.select("approvals", case_id=saved.id)
    tests = {test["id"]: test["differences"] for test in saved.tests}
    allowed: dict[str, list[int]] = {"yes": [], "no": []}
    changes_data = []
    for row in rows:
        if row["kind"] == "test" and row["test_id"] in tests:
            allowed[row["decision"]] += tests[row["test_id"]]
            changes_data.append(row["decision"])
    found = []
    reads = [
        json.loads(check_saved(row["scope_json"]))["data"]
        for row in rows
        if row["kind"] == "ai_data" and row["decision"] == "yes" and row["scope_json"] is not None
    ]
    if short := [w for start, w in MAY_READ.items() if any(d.startswith(start) for d in reads)]:
        found.append({"name": "AI could read", "words": [("text", ", ".join(short).capitalize())]})
    for decision, name in (("yes", "You approved"), ("no", "You declined")):
        numbers = sorted(set(allowed[decision]))
        if numbers:
            words: Pieces = [("text", "Changing ")]
            for number in numbers:
                words += [("text", ", ")] * (len(words) > 1)
                words.append(("code", saved.settings[number].name))
            found.append({"name": name, "words": [*words, ("text", " for tests")]})
        elif decision in changes_data:
            found.append({"name": name, "words": [("text", "Tests that can change data")]})
    if any(row["kind"] == "target" and row["decision"] == "yes" for row in rows):
        words = [("text", "Sending the test requests to both test targets")]
        found.append({"name": "Allowed at the start", "words": words})
    return found


# --- The report that can be copied


def copied_report(saved: Saved, first: dict[str, Any]) -> dict[str, Any]:
    """The keys and their order never change. A missing value is None."""
    case, content = saved.case, saved.content
    status = {"running": "running", "needs": "not_restored", "proven": "proven"}.get(
        saved.status, "stopped" if case["state"] == "stopped" else "not_proven"
    )
    if saved.waiting:
        status = "waiting_for_approval"
    ended = case["finished_at"]
    fix = next((cause["fix_by_ai"] for cause in saved.verified() if cause["fix_by_ai"]), None)
    return {
        "report_version": 1,
        "case": {
            "name": text_of(case["name"]),
            "ticket_id": None,
            "finished_at": moment(ended)["iso"] if ended and not saved.is_live else None,
        },
        "result": {
            "status": status,
            "summary": first["claim"],
            "stop_reason": content["case"]["stop_reason"],
        },
        "failure": {
            "request": text_of(case["endpoint"]),
            **{role: {"setup": SETUP[role], "response": answered(saved, role)} for role in ROLES},
        },
        "causes": [copied_cause(saved, cause) for cause in by_label(saved, content["causes"])],
        "differences": [
            {
                "setting": saved.settings[each["number"]].name,
                **{role: saved.settings[each["number"]].value(role) for role in ROLES},
                "result": label,
            }
            for each, label, _ in in_order(saved)
        ],
        "suggestion": None if fix is None else {"text": fix, "written_by_ai": True},
        "test_changes_undone": not saved.is_live and not saved.left,
        "not_covered": open_ends(saved),
    }


def answered(saved: Saved, role: str) -> str | None:
    """What the unchanged setup answered at the start."""
    for test in saved.tests:
        if (test["kind"], test["setup"]) == ("start", role):
            for request in saved.sent.get(test["id"], []):
                if request["result"] is not None and request["result"] == test["result"]:
                    return reply_words(saved, request)
    return None


def copied_cause(saved: Saved, cause: dict[str, Any]) -> dict[str, Any]:
    settings = saved.of(cause["differences"])
    found: dict[str, Any] = {
        "settings": [setting.name for setting in settings],
        "label": saved.label(cause) or "Not tested",
    }
    for kind in HOPED:
        done = [t for t in saved.tests_of(cause) if t["kind"] == kind and t["is_valid"]]
        found[f"{kind}_test"] = None
        if done:
            last = done[-1]
            words = {"pass": "works", "target failure": "fails"}
            found[f"{kind}_test"] = {
                "setup": SETUP[last["setup"]],
                "change": copied_change(settings, OTHER[last["setup"]]),
                "result": words.get(last["result"], "unclear"),
                "rounds": len(done),
                "requests_per_round": len(last["readings"].get("test", [])),
            }
    return found


def open_ends(saved: Saved) -> list[str]:
    """What was not tested, with the names of the settings."""
    lines = ["The case has not finished."] if saved.is_live else []
    found = in_order(saved)
    for label, words in (("Not tested", "not tested alone"), ("Not testable", "not testable")):
        names = [saved.settings[each["number"]].name for each, name, _ in found if name == label]
        if names:
            lines.append(f"{', '.join(names)}: {words}.")
    if saved.content["not_explored"]["larger_sets"]:
        lines.append("Larger combinations of differences were not all tried.")
    return lines

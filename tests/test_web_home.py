"""The list and the board of the web page (docs/DESIGN.md)."""

import json
import re

import pytest
from settings_api import SettingsApi, settings_case
from started_case import StartedCase
from table_api import with_headers
from test_web import TOKEN, P, Seen, T, solve, table_case, web_page

from whodiffit.db import open_database, open_to_read
from whodiffit.investigation import investigate
from whodiffit.redact import Hidden
from whodiffit.web.state import (
    STATUSES,
    failure_words,
    line_of,
    lines_of,
    moment,
    rules_of,
    status_words,
    waits_for,
)
from whodiffit.web.words import plain


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


def shown(database, case_id: int = 1) -> tuple[str, str]:
    (case,) = database.select("cases", id=case_id)
    line = line_of(database, case)
    return line["status"], plain(line["cause"])


def test_a_proven_case(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    assert shown(database) == ("proven", "headers.x-a")
    (line,) = lines_of(database)
    assert line["name"] == "Orders are refused for the second shop"
    assert line["error"] == "403 permission_missing"


def test_the_list_checks_the_rules_that_it_shows(tmp_path, database):
    """It reads only a few of them, and a secret in these is still left out."""
    solve(table_case(tmp_path / "case", database, "a"))
    (case,) = database.select("cases")
    rules = rules_of(case)
    assert rules_of(case, "failure", "no such rule") == {"failure": rules["failure"]}
    rules["failure"]["body"] = {"token": "made-up-word", "code": f"see {TOKEN}"}
    database.update("cases", 1, rules_json=Hidden(json.dumps(rules)))
    (line,) = lines_of(database)
    assert line["error"].startswith("403 ")
    assert TOKEN not in line["error"] and "made-up-word" not in line["error"]


def test_a_proven_pair_names_both_and_the_smallest_cause_wins(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "ab", **with_headers("a", "b", "c")))
    assert shown(database) == ("proven", "x-a with x-b")
    for alone in [each for each in database.select("causes") if each["label"] != "Verified"]:
        database.update("causes", alone["id"], label="Verified")
    assert shown(database)[1] in ("headers.x-a", "headers.x-b")


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda bad: P, "Failure did not repeat"),
        (lambda bad: T, "Working setup failed"),
        (lambda bad: T if len(bad) == 2 else P, "One direction worked"),
    ],
)
def test_a_case_without_proof_says_why(tmp_path, database, answer, reason):
    options = with_headers("a", "b", testable=("a",))  # so the pair cannot be tested
    api = table_case(tmp_path / "case", database, **options)
    api.answer = answer
    solve(api)
    assert shown(database) == ("open", reason)


@pytest.mark.parametrize(
    ("saved", "reason"),
    [
        ("The unchanged failing setup no longer gives its expected result.", "Results changed"),
        ("The request limit of this case is reached.", "Limit reached"),
        ("The user stopped the program.", "Stopped by you"),
        ("The program crashed.", "Program crashed"),
        ("Something that nobody knows yet.", "Stopped early"),
    ],
)  # fmt: skip
def test_a_case_that_stopped_says_why(tmp_path, database, saved, reason):
    api = table_case(tmp_path / "case", database, "a")
    api.started.runner.check_start()
    database.update("cases", 1, state="stopped", stop_reason=saved, finished_at=1.0)
    assert shown(database) == ("open", reason)


def test_what_a_running_case_does_now(tmp_path, database):
    api = table_case(tmp_path / "case", database, "a")
    seen, answer = [shown(database)], api.answer

    def look(bad):
        seen.append(shown(database))
        return answer(bad)

    api.answer = look
    solve(api)
    start, check, *tests = dict.fromkeys(seen)
    assert start == ("running", "Starting") and check == ("running", "Checking both setups")
    assert tests[0] == ("running", "Testing x-a with x-b")  # the search begins with everything
    assert ("running", "Testing headers.x-a") in tests


def test_a_test_that_must_be_allowed_waits_for_the_user(tmp_path, database):
    """Only while the question is open. It is not asked for a test that changes no data."""
    seen = []
    with SettingsApi("ab") as api:
        started = StartedCase(
            tmp_path / "case", database, api.address, sleep=lambda _: None, **settings_case("ab")
        )

        def ask(question: str) -> bool:
            if "May whodiffit run this test" in question:
                seen.append(shown(database))
                assert lines_of(database)[0]["status"] == "needs"
            return "/settings/b" not in question

        def tested(values):
            with open_to_read() as other:  # this is another thread
                waits.append(shown(other)[0])
            return right(values)

        waits, right = [], api.tested
        api.tested = tested
        started.started.approvals._ask = started.started.changes._ask = ask
        investigate(started.started, database, lambda _: None)
    assert seen and set(seen) == {("needs", "Waiting for approval")}
    assert waits and set(waits) == {"running"}


def test_a_change_that_is_not_undone_comes_before_any_result(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    test = database.select("tests")[-1]
    database.insert(
        "changes",
        test_id=test["id"],
        setup_id=test["setup_id"],
        difference_id=1,
        kind="setting",
        target="made-up",
        made_by="engine",
        state="not_restored",
        undo_steps=Hidden(json.dumps({"setup": "failing", "change": "/request/headers/x-a"})),
        reserve_requests=1,
        reserve_seconds=1.0,
        updated_at=1.0,
        updated_clock=1.0,
    )
    assert shown(database) == ("needs", "Change not undone")


def test_the_ai_can_be_waiting_for_what_it_may_read(tmp_path, database):
    api = table_case(tmp_path / "case", database, "a", mode="ai")
    api.started.runner.check_start()
    (case,) = database.select("cases")
    tests = database.select("tests")
    assert waits_for(database, case, rules_of(case), tests) == "answers"
    assert shown(database) == ("needs", "Waiting for answers")
    database.update("cases", 1, mode="no-ai")
    assert shown(database) == ("running", "Choosing the next test")


def test_running_cases_come_first_and_then_those_that_need_the_user(tmp_path, database):
    for number in range(5):
        solve(table_case(tmp_path / str(number), database, "a"))
        database.update("cases", number + 1, finished_at=1000.0 + number)
    database.update("cases", 2, state="running", finished_at=None, started_at=1.0)
    database.update("cases", 3, state="running", finished_at=None, started_at=2.0, mode="ai")
    for test in database.select("tests", case_id=3):
        if test["kind"] != "start":
            database.update("tests", test["id"], case_id=1)
    assert [(line["id"], line["status"]) for line in lines_of(database)] == [
        (2, "running"),
        (3, "needs"),
        (5, "proven"),
        (4, "proven"),
        (1, "proven"),
    ]


def test_the_page_holds_every_case_twice_with_the_right_numbers(tmp_path, database):
    """The script only hides and shows them, so all of them must be there."""
    for number, causes in enumerate(("a", "a", "")):
        solve(table_case(tmp_path / str(number), database, *causes))
    with web_page() as page:
        text = page.get("/").text
    seen = Seen(text)
    rows = [v["data-status"] for tag, v in seen.elements if tag == "tr" and v]
    cards = [v["data-status"] for tag, v in seen.elements if tag == "article"]
    assert sorted(rows) == sorted(cards) == ["open", "proven", "proven"]
    counts = re.findall(r'data-count="(\w*)">(\d+)<', text)
    each = [("running", "0"), ("needs", "0"), ("proven", "2"), ("open", "1")]
    assert counts == [("", "3"), *each, *each]
    lanes = [v["data-lane"] for _, v in seen.elements if "data-lane" in v]
    assert lanes == list(STATUSES)


def test_the_list_has_pages_that_wait_for_the_script(tmp_path, database):
    """Without the script, the buttons stay hidden and every case is in the list."""
    solve(table_case(tmp_path / "case", database, "a"))
    with web_page() as page:
        seen = Seen(page.get("/").text)
    (pager,) = [v for _, v in seen.elements if v.get("class") == "pager"]
    assert "hidden" in pager
    given = [v["value"] for tag, v in seen.elements if tag == "option"]
    assert given == ["", "", "today", "7", "30", "25", "50", "100", ""]  # cause, time, size, error
    assert [v["data-turn"] for _, v in seen.elements if "data-turn" in v] == ["-1", "1"]
    assert not [v for tag, v in seen.elements if tag == "tr" and "hidden" in v]


def test_times_and_replies_in_words():
    assert re.fullmatch(r"\d{1,2} [A-Z][a-z]{2} 20\d\d, \d\d:\d\d", moment(1.8e9)["text"])
    assert re.fullmatch(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d", moment(1.8e9)["iso"])
    assert [status_words(each) for each in (200, 799, None)] == ["200 OK", "799", "no reply"]
    assert failure_words({"status": None, "timeout": True}) == "no reply"
    assert failure_words({"status": 500, "body": {}}) == "500"
    assert failure_words({}) == ""

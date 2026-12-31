"""What the page of one case says, in each state that a case can have (docs/DESIGN.md)."""

import json

import pytest
from scripted_model import COMPARE, SEARCH, asks, says, suggest
from scripted_model import test_of as prove
from settings_api import SettingsApi, settings_case
from started_case import StartedCase
from table_api import with_headers
from test_web import P, T, solve, table_case, with_ai

from whodiffit.db import open_database
from whodiffit.investigation import investigate
from whodiffit.redact import Hidden
from whodiffit.web.app import case_of, saved_content, shown_case
from whodiffit.web.words import plain


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


def shown(database, case_id: int = 1) -> dict:
    (case,) = database.select("cases", id=case_id)
    return shown_case(database, case_id, saved_content(database, case))


def said(page: dict) -> str:
    """Everything that the first section says."""
    first = page["first"]
    lines = [plain(line) for block in first["blocks"] for line in block["lines"]]
    return " ".join([first["claim"], first["under"], *lines])


def cells(page: dict) -> list[list[tuple[str, str]]]:
    return [
        [(cell["is"], cell["words"]) for cell in row["cells"]] for row in page["first"]["proof"]
    ]


def titles(page: dict) -> list[str]:
    return [plain(step["title"]) for step in page["steps"]]


def results(page: dict, table: str = "differences") -> dict[str, str]:
    return {plain(row[0]): row[-1][0][1] for row in page["tables"][table]["rows"]}


# --- A cause is proven


def test_a_proven_cause_is_said_in_both_directions(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    page = shown(database)
    first = page["first"]
    assert page["status"] == ["ok", "Proven"] and first["slug"] == "result"
    assert first["claim"] == (
        "Changing x-a to good fixes the failing setup. Changing it to bad breaks the working setup."
    )
    assert first["under"].startswith("Verified: both results held in two rounds, ")
    works, fails = ("works", "Works"), ("fails", "Fails")
    assert cells(page) == [[fails, works, fails], [works, fails, works]]
    assert [cell["reply"] for cell in first["proof"][0]["cells"]] == [
        "403 permission_missing",
        "200 OK",
        "403 permission_missing",
    ]
    assert results(page) == {"headers.x-a": "Verified", "headers.x-b": "Not tested"}
    assert [stage["is"] for stage in first["stages"]] == ["done"] * 4


def test_a_pair_is_named_together(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "ab", **with_headers("a", "b", "c")))
    page = shown(database)
    assert "x-a" in page["first"]["claim"] and "x-b" in page["first"]["claim"]
    assert page["first"]["under"].startswith("Verified together: ")
    found = results(page)
    assert found["x-a with x-b"] == "Verified"
    assert "Verified" not in (found["headers.x-a"], found["headers.x-b"])


def test_the_fix_of_the_ai_is_marked_and_ours_is_not(tmp_path, database):
    solve(table_case(tmp_path / "1", database, "a"))
    fix = asks(suggest("D1", suggested_fix="Send good."))
    with_ai(table_case(tmp_path / "2", database, "a"), asks(COMPARE), fix, asks(prove("C2")))
    ours, by_ai = (shown(database, number)["first"]["blocks"][0] for number in (1, 2))
    assert plain(ours["title"]) == "Suggested fix"
    assert (
        plain(by_ai["title"]) == "Suggested fix (AI)" and plain(by_ai["lines"][0]) == "Send good."
    )


# --- Nothing is proven


@pytest.mark.parametrize(
    ("answer", "claim", "under"),
    [
        (
            lambda bad: P,
            "The failure did not repeat, so testing stopped.",
            "The failing setup gave this failure in 0 of ",
        ),
        (
            lambda bad: T,
            "The working setup did not work, so testing stopped.",
            "The working setup worked in 0 of ",
        ),
        (
            lambda bad: T if len(bad) == 2 else P,
            "fixes the failing setup, but",
            "Unconfirmed: only one direction worked, so this is not proof.",
        ),
    ],
)
def test_without_proof_the_page_claims_none(tmp_path, database, answer, claim, under):
    api = table_case(tmp_path / "case", database, **with_headers("a", "b", testable=("a",)))
    api.answer = answer
    solve(api)
    page = shown(database)
    assert page["status"] == ["warn", "Not proven"]
    assert claim in page["first"]["claim"] and page["first"]["under"].startswith(under)
    assert "Verified" not in json.dumps(page)
    assert plain(page["first"]["blocks"][0]["title"]) == "Next step"


def test_a_ruled_out_cause_does_not_point_to_another_one(tmp_path, database):
    api = table_case(tmp_path / "case", database, "b", **with_headers("a", "b", testable=("a",)))
    with_ai(api, asks(COMPARE), asks(suggest("D1")), asks(prove("C1")))
    page = shown(database)
    assert page["first"]["claim"] == "None of the suspected causes had an effect."
    assert "This does not show what the cause is." in page["first"]["under"]
    assert results(page) == {"headers.x-a": "Ruled out", "headers.x-b": "Not testable"}


@pytest.mark.parametrize(
    ("reason", "claim"),
    [
        ("The request limit of this case is reached.", "A limit was reached before"),
        ("The user stopped the program.", "You stopped this case before"),
        ("The program crashed.", "The program ended before"),
        ("Something that nobody knows yet.", "Testing stopped before"),
    ],
)
def test_a_case_that_stopped_says_why(tmp_path, database, reason, claim):
    api = table_case(tmp_path / "case", database, "a")
    api.started.runner.check_start()
    database.update("cases", 1, state="stopped", stop_reason=reason, finished_at=5.0)
    page = shown(database)
    assert page["first"]["claim"] == f"{claim} a cause was proven."
    assert reason in page["first"]["under"]
    assert page["steps"][-1]["text"] == reason
    assert page["report"]["result"] == {
        "status": "stopped",
        "summary": page["first"]["claim"],
        "stop_reason": reason,
    }


# --- The user must do something


def test_a_change_that_is_not_undone_says_what_to_put_back(tmp_path, database):
    sent = []

    def write(values, name, value):
        sent.append(name)
        if len(sent) == 1:
            values[name] = value  # it is never undone, although the API says so

    with SettingsApi("ab") as api:
        api.write = write
        case = tmp_path / "case"
        started = StartedCase(
            case, database, api.address, sleep=lambda _: None, **settings_case("ab")
        )
        investigate(started.started, database, lambda _: None)
    page = shown(database)
    assert page["status"] == ["bad", "Needs you"] and page["first"]["slug"] == "what-to-do"
    assert page["first"]["claim"].startswith("Set a back to ")
    assert page["first"]["blocks"][1]["command"] == "whodiffit restore 1"
    assert page["report"]["result"]["status"] == "not_restored"
    assert page["report"]["test_changes_undone"] is False


def test_a_question_in_the_terminal_is_shown_on_the_page(tmp_path, database):
    seen = []
    with SettingsApi("ab") as api:
        case = tmp_path / "case"
        started = StartedCase(
            case, database, api.address, sleep=lambda _: None, **settings_case("ab")
        )

        def ask(question: str) -> bool:
            if "May whodiffit run this test" in question:
                seen.append(shown(database))
            return "/settings/b" not in question

        started.started.approvals._ask = started.started.changes._ask = ask
        investigate(started.started, database, lambda _: None)
    assert seen
    for page in seen:
        first = page["first"]
        assert first["claim"] == "Approve or decline the next test in the terminal."
        assert (first["slug"], first["title"]) == ("progress", "What to do")
        assert page["tab"].startswith("Needs you: ")
        assert page["report"]["result"]["status"] == "waiting_for_approval"
    after = shown(database)
    words = {each["name"]: plain(each["words"]) for each in after["approvals"]}
    assert words["You approved"] == "Changing settings.a for tests"
    assert words["You declined"].startswith("Changing ") and "settings.b" in words["You declined"]


# --- While it runs


def test_nothing_is_called_proven_before_a_label_says_so(tmp_path, database):
    """Looks before every request."""
    api = table_case(tmp_path / "case", database, "a")
    seen, answer = [], api.answer

    def look(bad):
        page, labels = shown(database), [c["label"] for c in database.select("causes")]
        assert page["is_live"] and page["first"]["slug"] == "progress"
        assert ("Verified" in json.dumps(page)) == ("Verified" in labels)
        if "Verified" not in labels:
            assert "fixes" not in said(page)
        assert page["report"]["result"]["status"] == "running"
        assert page["report"]["case"]["finished_at"] is None
        seen.append(page["first"]["claim"])
        return answer(bad)

    api.answer = look
    solve(api)
    claims = list(dict.fromkeys(seen))
    assert claims[:2] == ["Checking the working setup.", "Checking the failing setup."]
    assert claims[2].startswith("Searching: testing ")
    assert "Testing the opposite change in the working setup." in claims


def test_the_newest_step_comes_first_while_the_case_runs(tmp_path, database):
    solve(table_case(tmp_path / "case", database, "a"))
    in_the_end = titles(shown(database))
    database.update("cases", 1, state="running", finished_at=None)
    assert titles(shown(database)) == in_the_end[::-1]


# --- Steps


def test_a_cause_is_suspected_before_it_is_tested(tmp_path, database):
    with_ai(
        table_case(tmp_path / "case", database, "b", **with_headers("a", "b")),
        asks(COMPARE),
        asks(prove("C9")),
        asks(suggest("D1", why="It looks odd.")),
        asks(prove("C1")),
        asks(suggest("D2")),
        asks(prove("C2")),
    )
    page = shown(database)
    assert titles(page)[:7] == [
        "Checked both setups",
        "Compared the two setups (AI)",
        "whodiffit refused what the AI asked for",
        "Suspected headers.x-a (AI)",
        "Ruled out headers.x-a",
        "Suspected headers.x-b (AI)",
        "Verified headers.x-b",
    ]
    assert page["steps"][3]["text"] == "It looks odd."


def test_what_the_search_found_stands_after_the_search(tmp_path, database):
    api = table_case(tmp_path / "case", database, "a")
    with_ai(api, asks(COMPARE), asks(SEARCH), says("Stop"))
    names = titles(shown(database))
    at = names.index("Searched for the cause")
    assert names[at + 1] == "Verified headers.x-a" and names.count("Verified headers.x-a") == 1


# --- The other sections


def test_only_cases_with_the_same_failure_are_similar(tmp_path, database):
    for number in range(4):
        solve(table_case(tmp_path / str(number), database, "a"))
    database.update("cases", 1, failure_code=Hidden('"other_code"'))
    database.update("cases", 2, state="stopped")
    (similar,) = shown(database, 4)["similar"]
    assert similar["id"] == 3
    assert plain(similar["words"]) == ("Same endpoint and error. Its proven cause was headers.x-a.")
    database.update("cases", 3, endpoint=Hidden("GET /[CUSTOMER_A_ID]"))
    database.update("cases", 4, endpoint=Hidden("GET /[CUSTOMER_A_ID]"))
    assert shown(database, 4)["similar"] == []  # the name can stand for another value there


def test_showing_one_case_does_not_read_the_others(tmp_path, database, monkeypatch):
    """A running page asks every two seconds, so this must not grow with the number of cases."""
    for name in ("a", "b"):
        solve(table_case(tmp_path / name, database, "a"))
    seen, select = [], database.select

    def watched(table, **equals):
        seen.append((table, equals))
        return select(table, **equals)

    monkeypatch.setattr(database, "select", watched)
    assert case_of(database, 1)["id"] == 1
    assert seen == [("cases", {"id": 1}), ("causes", {"case_id": 1})]


def test_a_value_that_is_missing_is_not_made_up(tmp_path, database):
    options = with_headers("a", "b")
    del options["failing"]["request"]["headers"]["x-a"]
    solve(table_case(tmp_path / "case", database, "a", **options))
    page = shown(database)
    (row,) = [r for r in page["tables"]["differences"]["rows"] if plain(r[0]) == "headers.x-a"]
    assert [plain(cell) for cell in row[1:3]] == ["good", "missing"]
    (copied,) = [d for d in page["report"]["differences"] if d["setting"] == "headers.x-a"]
    assert (copied["working"], copied["failing"]) == ("good", None)


def test_the_copied_report_always_has_the_same_keys(tmp_path, database):
    solve(table_case(tmp_path / "1", database, "a"))
    api = table_case(tmp_path / "2", database, "a")
    empty = shown(database, 2)["report"]  # nothing was sent yet
    api.started.runner.check_start()
    full, begun = shown(database, 1)["report"], shown(database, 2)["report"]
    for name in ("case", "result", "failure"):
        assert list(full[name]) == list(empty[name]) == list(begun[name])
    assert list(full) == list(empty) == list(begun) == [
        "report_version", "case", "result", "failure", "causes", "differences", "suggestion",
        "test_changes_undone", "not_covered",
    ]  # fmt: skip
    assert empty["failure"]["working"]["response"] is None
    assert begun["failure"]["working"]["response"] == "200 OK"
    (cause,) = full["causes"]
    assert (cause["settings"], cause["label"]) == (["headers.x-a"], "Verified")
    assert (cause["repair_test"]["result"], cause["break_test"]["result"]) == ("works", "fails")
    assert cause["repair_test"]["rounds"] == cause["break_test"]["rounds"] == 2
    assert full["case"]["ticket_id"] is None and full["suggestion"] is None

"""The report (docs/PRD.md section 8), built from saved rows only."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from practice_shop import DEVELOPMENT, case_of
from settings_api import SettingsApi, settings_case
from started_case import StartedCase
from table_api import TableApi, save_tests, with_headers

from practice_api.launcher import PracticeApi
from whodiffit.db import open_database
from whodiffit.investigation import investigate
from whodiffit.reader import save_sources
from whodiffit.redact import Hidden
from whodiffit.report import (
    block,
    indented,
    listed,
    markdown_of,
    not_explored,
    save_report,
    verified,
)
from whodiffit.runner.runner import Runner

NOWHERE = "http://127.0.0.1:9"
P, T, U = "pass", "target failure", "unclear"
COMMAND = Path(sys.executable).with_name("whodiffit")


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


@pytest.fixture
def table(tmp_path, database):
    """A case where only request headers differ. `answer` says how the API replies to each set."""

    def make(answer, names="abc", **options) -> TableApi:
        options = with_headers(*names) | options
        return TableApi(StartedCase(tmp_path / "case", database, NOWHERE, **options), answer)

    return make


def reported(api: TableApi) -> tuple[dict, str]:
    """Run the case. Returns what its report holds, and how it is written."""
    investigate(api.started.started, api.started.database, lambda _: None)
    return saved_report(api.started.database)


def saved_report(database) -> tuple[dict, str]:
    (saved,) = database.select("reports")
    return json.loads(saved["content_json"].text), saved["markdown"].text


def outside_code(markdown: str) -> str:
    """What a Markdown viewer reads as Markdown. A code block ends only with a fence as long."""
    outside, fence = [], None
    for line in markdown.split("\n"):
        ticks = re.match(r" {0,3}(`{3,})(.*)$", line)
        if fence is None and ticks and "`" not in ticks[2]:
            fence = ticks[1]
        elif fence is None:
            outside.append(line)
        elif ticks and len(ticks[1]) >= len(fence) and not ticks[2].strip():
            fence = None
    assert fence is None, "a code block does not end"
    return "\n".join(outside)


def fails_with(*sets: str):
    return lambda bad: T if any(set(names) <= bad for names in sets) else P


# --- Every item in PRD.md section 8


@pytest.mark.parametrize(
    ("number", "cause", "words"),
    [
        (1, ["/settings/orders_read"], "This cause has only one part"),
        (2, ["/request/headers/x-api-version", "/settings/region"], "No single unit could be"),
        (3, None, "No single unit could be"),
    ],
)
def test_f7_the_report_has_everything_an_engineer_needs(tmp_path, database, number, cause, words):
    fault = DEVELOPMENT / f"case-00{number}/fault.toml"
    with PracticeApi(fault, tmp_path / "requests.jsonl") as api:
        started = StartedCase(tmp_path / "case", database, api.address, **case_of(fault))
        investigate(started.started, database, lambda _: None)
    content, text = saved_report(database)
    (case,) = database.select("cases")
    assert case["state"] == "finished" and case["finished_at"] >= case["started_at"]
    # The failure, and whether both starting results were confirmed
    failure = json.loads(content["failure"])
    assert f"matches this:\n\n{block(indented(content['failure']))}" in text
    expected = case_of(fault)["failing"]["response"]
    assert (failure["status"], failure["body"]) == (
        expected["status"],
        {"/code": expected["body"]["code"]},
    )
    assert "| failing | target failure | 8 of 8 | yes |" in text
    assert "| working | pass | 8 of 8 | yes |" in text
    # The differences found
    rows = database.select("differences")
    assert [each["path"] for each in content["differences"]] == [r["path"].text for r in rows]
    assert all(f'"{row["path"].text}" = ' in text for row in rows)
    # Each suspected cause, with its label and evidence, also those that turned out wrong
    causes = {row["id"]: row["label"] for row in database.select("causes")}
    assert {each["id"]: each["label"] for each in content["causes"]} == causes
    assert all(f"**{label}**" in text for label in causes.values())
    assert ("turned out wrong" in text) == ("Ruled out" in causes.values())
    # The tests that were run: conditions, number of repeats and results
    tests = database.select("tests")
    assert [each["id"] for each in content["tests"]] == [row["id"] for row in tests]
    readings = sum(len(some) for each in content["tests"] for some in each["readings"].values())
    assert readings == len([row for row in database.select("requests") if row["result"]])
    assert readings == sum(each["count"] for each in content["replies"])
    # Request and response evidence, with secrets hidden
    kinds = {(each["setup"], each["result"]) for each in content["replies"]}
    assert kinds == {(setup, result) for setup in ("working", "failing") for result in (P, T)}
    assert "Bearer [CUSTOMER_B_TOKEN]" in text and "made-up-token" not in text
    assert "[CUSTOMER_B_ID]" in text and "cust-" not in text
    # The suggested fix
    (best,) = [each for each in content["causes"] if f"It is cause {each['id']}," in text]
    paths = [content["differences"][place - 1]["path"] for place in best["differences"]]
    assert cause is None or paths == cause
    fix = text[text.index("Suggested fix") : text.index("## The failure")]
    rows = {row["path"].text: row for row in rows}
    for path in paths:
        now, wanted = rows[path]["failing_value"].text, rows[path]["working_value"].text
        assert "in this order" not in fix
        assert f'"{path}"\n  now:    "{path}" = {now}\n  change: "{path}" = {wanted}' in fix
    # What the result does not cover
    assert words in text and "Larger combinations of differences were not all tried." in text


@pytest.mark.covers("TE-03")
def test_what_repairs_and_what_causes_the_failure_are_reported_apart(table):
    content, text = reported(table(fails_with("ab")))
    one_way = [each["id"] for each in content["causes"] if each["worked_in"] == ["repair"]]
    assert "Enough to repair the failing setup, but not shown to cause the failure" in text
    assert f"in the working one: cause {', '.join(map(str, one_way))}. This" in text
    assert "Enough to cause" not in text


@pytest.mark.covers("TE-14")
def test_a_case_that_stops_later_keeps_its_verified_cause_and_says_why_it_stopped(table):
    """The pair is Verified. Then the unchanged setups drift, while a smaller set is tested."""
    readings = 0

    def answer(bad):
        nonlocal readings
        readings += 1
        return U if readings > 80 else fails_with("a", "b")(bad)

    content, text = reported(table(answer, "ab"))
    assert content["case"]["state"] == "stopped"
    assert "**Result: a cause is Verified.**" in text
    assert "**The case stopped early.** The unchanged" in text and "gives its expected" in text
    assert "Verified, may not be minimal" in text
    invalid = [each for each in content["tests"] if not each["is_valid"]]
    assert invalid and all(f"| no. {each['reason']} |" in text for each in invalid)


def test_a_report_without_a_proven_cause_says_so_and_what_to_do(table):
    api = table(lambda bad: P if api.role == "working" else T)
    content, text = reported(api)
    assert "**Result: the cause is not proven.**" in text and "Suggested fix" not in text
    assert "This is only a possibility. It was not tested." in text
    assert "The search found no cause to prove" in text
    assert content["causes"] == content["not_explored"]["pairs"] == []


def test_causes_that_turned_out_wrong_are_named(table):
    """Only both together break or repair anything, so each one alone is Ruled out."""

    def answer(bad):
        return T if bad == {"a", "b"} or (bad and api.role == "failing") else P

    api = table(answer, "ab")
    content, text = reported(api)
    assert [each["label"] for each in content["causes"]] == ["Verified", "Ruled out", "Ruled out"]
    assert "The causes that are Ruled out turned out wrong" in text
    assert "No single unit could be removed in these tests." in text


def test_without_the_expected_starting_results_the_report_is_inconclusive(table):
    content, text = reported(table(lambda bad: P))
    assert "**Result: inconclusive.**" in text and "No cause was tested." in text
    assert "| failing | target failure | 0 of 8 | no |" in text
    assert "The two setups did not give their expected results at the start." in text
    assert content["causes"] == []


def with_limit(requests: int, names: str = "abc") -> dict:
    change = with_headers(*names)["change"]
    limit = f"[limits]\nrequests = {requests}\n\n[targets.working]"
    return {"change": lambda text: change(text).replace("[targets.working]", limit, 1)}


@pytest.mark.parametrize("stopped_by", ["the limit", "the user"])
def test_a_start_that_did_not_finish_is_not_called_a_wrong_result(table, stopped_by):
    """Every reading until then was the expected one."""

    def answer(bad):
        if stopped_by == "the user" and len(api.sent) == 12:
            raise KeyboardInterrupt
        return fails_with("a")(bad)

    api = table(answer, **(with_limit(12) if stopped_by == "the limit" else {}))
    try:
        _, text = reported(api)
    except KeyboardInterrupt:
        _, text = saved_report(api.started.database)
    (case,) = api.started.database.select("cases")
    reason = "The user stopped the program." if stopped_by == "the user" else "request limit"
    assert case["state"] == "stopped" and reason in case["stop_reason"]
    assert reason in text
    assert "**Result: inconclusive.** The starting check did not finish" in text
    assert "did not both give" not in text and "Correct the" not in text
    assert "Remove what stopped the case, and start a new one." in text
    assert "Look for something" not in text  # nothing was tested, so nothing points there
    assert "| working | pass | 8 of 8 | yes |" in text
    assert "| failing | target failure | 4 of 4 | did not finish |" in text


def test_a_limit_that_stopped_the_work_is_in_the_report(table):
    names = "abcdefgh"
    api = table(fails_with("dg"), names, **with_limit(140, names))
    content, text = reported(api)
    assert "not enough requests left" in text and "of at most 140 requests" in text
    searches = [each for each in content["tests"] if each["kind"] == "search"]
    assert any(each["is_valid"] for each in searches)  # only a drift throws them out


def proven_by_hand(started, *results: dict) -> tuple[dict, str]:
    """The report of a case whose starting checks and tests are written directly.

    Each of `results` is for one unit, in their order, as for `save_tests`.
    """
    for role, result in (("working", P), ("failing", T)):
        started.database.insert(
            "tests",
            case_id=1,
            setup_id=started.setup_ids[role],
            kind="start",
            state="finished",
            result=result,
            valid=1,
        )
    for unit, tests in zip(started.runner.units, results, strict=False):
        save_tests(started, started.runner.add_cause([unit], "search"), **tests)
    save_report(started.database, 1)
    return saved_report(started.database)


PROVEN = {"repair_1": P, "break_1": T, "repair_2": P, "break_2": T}


@pytest.mark.parametrize(("setup", "is_told"), [("failing", True), ("working", False)])
def test_the_fix_says_that_a_new_credential_is_needed(tmp_path, database, setup, is_told):
    case = settings_case("a", times={"a": (0, 5, "longest_effect_seconds = 0\n")})
    edit = case.pop("change")

    def change(text: str) -> str:
        return edit(text).replace(
            f'setup = "{setup}"\n', f'setup = "{setup}"\nnew_credential = true\n'
        )

    started = StartedCase(tmp_path / "case", database, NOWHERE, change=change, **case)
    _, text = proven_by_hand(started, PROVEN)
    assert "Suggested fix" in text
    assert ("Then make a new credential for the failing setup" in text) == is_told


def test_the_fix_does_not_say_to_copy_a_value_that_changes_on_every_run(tmp_path, database):
    path = "/request/headers/x-sent-at"
    more = f'\n[[changes]]\nkind = "request"\npath = "{path}"\n'
    started = StartedCase(tmp_path / "case", database, NOWHERE, change=lambda text: text + more)
    names = [unit.differences[0].path for unit in started.runner.units]
    results = [PROVEN if name == path else {} for name in names]
    _, text = proven_by_hand(started, *results)
    assert "changes on every run, so do not copy it" in text


def with_group(text: str) -> str:
    group = '["/request/headers/x-b", "/request/headers/x-a"]'
    text = with_headers("a", "b", "c")["change"](text)
    return text.replace("[targets.working]", f"groups = [{group}]\n\n[targets.working]", 1)


def test_the_fix_says_nothing_about_a_group_that_is_not_in_it(table):
    content, text = reported(table(fails_with("c"), change=with_group))
    assert content["groups"] == [[2, 1]] and "Suggested fix" in text
    assert "Change differences" not in text


def test_a_group_keeps_its_order_in_the_fix(table):
    content, text = reported(table(fails_with("abc", "abd"), change=with_group))
    assert content["groups"] == [[2, 1]]
    assert "Differences 2 and 1 always change together, in this order." in text
    fix = text[text.index("Suggested fix") : text.index("## The failure")]
    assert fix.index("x-b") < fix.index("x-a") < fix.index("x-c")
    # The place of difference 3 was not a part of the group, so nothing is said about it.
    assert "make this change in the failing setup. Change differences 2 and 1 in this order." in fix


def test_a_declined_test_of_an_automatic_change_is_not_called_yours(tmp_path, database):
    case = settings_case("a", times={"a": (0, 5, "longest_effect_seconds = 0\n")})
    with SettingsApi("a") as api:
        started = StartedCase(tmp_path / "case", database, api.address, **case)
        started.approvals._ask = lambda question: False
        investigate(started.started, database, lambda _: None)
    _, text = saved_report(database)
    assert "Allow the tests that you declined: 1." in text and "by hand: 1" not in text


@pytest.mark.parametrize("names", ["a", "b"])
def test_a_test_that_the_user_did_not_finish_is_the_next_step(tmp_path, database, names):
    """No new credential for `a`, or the change of `b` was not made."""
    settling = "longest_effect_seconds = 0\n" + "new_credential = true\n" * (names == "a")
    times = {names: (0, 5, settling)}
    case = settings_case(names, times=times, manual="b")
    with SettingsApi(names) as api:
        started = StartedCase(tmp_path / "case", database, api.address, **case)
        investigate(started.started, database, lambda _: None)
    content, text = saved_report(database)
    assert content["not_explored"]["declined"] == []
    assert "In a new case, finish the tests that did not finish: 1." in text


@pytest.mark.parametrize("is_thrown_out", [False, True])
def test_nobody_is_told_to_allow_what_was_never_asked(tmp_path, database, is_thrown_out):
    """The case stops before the search comes to `m`, which the user would change, or its test
    finished and does not count.
    """
    times = dict.fromkeys("am", (0, 5, "longest_effect_seconds = 0\n"))
    case = settings_case("am", times=times, manual="m")
    started = StartedCase(tmp_path / "case", database, NOWHERE, **case)
    if is_thrown_out:
        save_tests(
            started, started.runner.add_cause(started.runner.units[1:], "search"), repair_1=P
        )
        database.update("tests", 1, valid=0)
    content, text = proven_by_hand(started)
    assert content["not_explored"]["manual_sets"] == [[2]] and "Allow the tests" not in text
    assert "did not finish" not in text


def test_a_case_without_any_search_says_that_larger_combinations_were_not_tried(table):
    def change(text: str) -> str:
        text = with_headers(*"abc")["change"](text)
        return text.replace("[targets.working]", "[limits]\nrequests = 16\n\n[targets.working]", 1)

    content, text = reported(table(fails_with("a"), change=change))
    assert content["not_explored"]["pairs"] == [[1, 2], [1, 3], [2, 3]]
    assert "Larger combinations of differences were not all tried." in text


@pytest.mark.parametrize("while_proving", ["repair", "break"])
def test_search_results_are_thrown_out_when_an_unchanged_setup_drifts(table, while_proving):
    """docs/TEST_ENGINE.md section 5."""
    drifted = False

    def answer(bad):
        nonlocal drifted
        searched = [t for t in database.select("tests") if t["kind"] == "search"]
        proving = [t for t in database.select("tests") if t["kind"] == while_proving]
        drifted |= bool(searched and proving)
        return U if drifted else fails_with("a")(bad)

    api = table(answer, "abcd")
    database = api.started.database
    content, text = reported(api)
    searches = [each for each in content["tests"] if each["kind"] == "search"]
    assert "no longer gives its expected result" in content["case"]["stop_reason"]
    assert searches and not any(each["is_valid"] for each in searches)
    assert text.count("| no. Thrown out") == len(searches)
    assert [1, 2] in [each["differences"] for each in searches]
    assert [1, 2] in content["not_explored"]["pairs"]


def test_what_was_not_explored_is_listed(tmp_path, database):
    """`a` is changed by whodiffit and `m` by the user, who says no."""
    same = (0, 2, 'longest_effect_seconds = 0\naudit_log = "Admin page"\n')
    case = settings_case("am", times=dict.fromkeys("am", same), manual="m")
    with SettingsApi("am") as api:
        started = StartedCase(tmp_path / "case", database, api.address, **case)
        started.approvals._ask = lambda question: "/settings/m" not in question
        investigate(started.started, database, lambda _: None)
    content, text = saved_report(database)
    assert content["not_explored"]["declined"] == [[2], [1, 2]]
    assert "You declined a test of: 2, 1 with 2." in text
    assert "Allow the tests that you declined: 2, 1 with 2." in text


def test_groups_and_what_cannot_be_tested_are_listed(table):
    def change(text):
        text = with_headers(*"abc", testable=("a", "b"))["change"](text)
        group = '["/request/headers/x-a", "/request/headers/x-b"]'
        return text.replace("[targets.working]", f"groups = [{group}]\n\n[targets.working]", 1)

    content, text = reported(table(fails_with("ab"), change=lambda t: change(t)))
    assert (
        content["groups"] == [[1, 2]]
        and "Differences 1 and 2 always change together, in this order." in text
    )
    assert "This cause has only one part" in text
    assert "Could not be tested in both setups: 3." in text
    assert content["not_explored"]["pairs"] == []  # the only pair has a part that cannot be tested
    assert "how to change it: not described in the working setup" in text


def test_a_set_whose_only_test_did_not_finish_counts_as_not_tested(table):
    started = table(fails_with("a"), "ab").started
    cause = started.runner.add_cause(started.runner.units[:1], "search")
    save_tests(started, cause, repair_1=P)
    started.database.update("tests", 1, state="unfinished", result=None, valid=0)
    assert not_explored(started.database, 1).single_units == [
        frozenset({"/request/headers/x-a"}),
        frozenset({"/request/headers/x-b"}),
    ]


def test_a_pair_that_needs_the_user_is_listed_once(tmp_path, database):
    """`a` worked in one direction, so it is wanted together with `m`, which the user changes."""
    times = dict.fromkeys("am", (0, 5, "longest_effect_seconds = 0\n"))
    case = settings_case("am", times=times, manual="m")
    started = StartedCase(tmp_path / "case", database, NOWHERE, **case)
    (a, _) = started.runner.units
    save_tests(started, started.runner.add_cause([a], "search"), repair_1=P, break_1=P)
    left = not_explored(database, 1)
    both_paths = frozenset({"/settings/a", "/settings/m"})
    assert left.manual_sets == [frozenset({"/settings/m"}), both_paths]
    assert left.pairs == []


def test_a_cause_that_worked_in_one_direction_is_the_first_thing_to_look_at(table):
    """The first cause works in one direction, the second in none, and the third in both."""
    started = table(fails_with("a")).started
    content, text = proven_by_hand(
        started,
        {"repair_1": P, "break_1": P},
        {"repair_1": T, "break_1": P},
        {"repair_1": P, "break_1": T},
    )
    assert [each["worked_in"] for each in content["causes"]] == [
        ["repair"],
        [],
        ["repair", "break"],
    ]
    assert "Look at cause 1 first." in text
    assert "shown to cause the failure in the working one: cause 1. This" in text


def test_a_direction_that_was_never_tested_is_not_called_one_that_did_not_work(table):
    _, text = proven_by_hand(table(fails_with("a")).started, {"repair_1": P})
    assert "Look at cause" not in text


def test_a_direction_whose_test_was_not_valid_did_not_show_anything(table):
    started = table(fails_with("a")).started
    cause = started.runner.add_cause(started.runner.units[:1], "search")
    save_tests(started, cause, repair_1=P, break_1=P)
    (unfair,) = started.database.select("tests", kind="break")
    started.database.update("tests", unfair["id"], valid=0, invalid_reason="x")
    _, text = proven_by_hand(started)
    assert "Look at cause" not in text


def test_a_value_that_changes_on_every_run_is_marked(tmp_path, database):
    StartedCase(tmp_path / "case", database, NOWHERE)
    save_report(database, 1)
    content, text = saved_report(database)
    marked = [each["path"] for each in content["differences"] if each["changes_every_run"]]
    assert marked == ["/request/headers/x-sent-at"]
    assert text.count("it changes on every run") == 1


def test_something_that_is_still_changed_comes_first(tmp_path, database):
    """The API accepts the undo and ignores it."""
    same = (0, 2, 'longest_effect_seconds = 0\naudit_log = "Admin page"\n')
    case = settings_case("a", times={"a": same})
    with SettingsApi("a") as api:
        write, writes = api.write, []

        def once(values, name, value):
            writes.append(value)
            if len(writes) == 1:
                write(values, name, value)

        api.write = once
        started = StartedCase(
            tmp_path / "case", database, api.address, sleep=lambda _: None, **case
        )
        investigate(started.started, database, lambda _: None)
    content, text = saved_report(database)
    assert content["changes_left"] == [1]
    assert "**Something may still be changed in the test setup.**" in text
    next_step = text[text.index("## What to do next") :]
    assert next_step.splitlines()[2].startswith("First run `whodiffit restore 1`")


@pytest.mark.parametrize(
    ("problem", "reason"),
    [
        (KeyboardInterrupt(), "The user stopped the program."),
        (OSError("made-up-secret"), "The program had an error."),
    ],
)
def test_a_program_that_is_interrupted_still_saves_a_report(table, monkeypatch, problem, reason):
    def interrupted(*_):
        raise problem

    monkeypatch.setattr(Runner, "search_test", interrupted)
    api = table(fails_with("a"))
    with pytest.raises(type(problem)):
        reported(api)
    content, text = saved_report(api.started.database)
    assert content["case"]["state"] == "stopped" and reason in text
    assert "made-up-secret" not in api.started.everything_saved()


# --- Text that is not trusted


IMAGE = "![x](http://evil.test/i.png) <img src=//evil.test> [a](http://evil.test)"


@pytest.mark.covers("SE-51")
def test_text_from_outside_cannot_add_a_link_or_an_image(tmp_path, database):
    """In a value, a name, a path, a reply and a log. It also tries to end the code block."""
    evil = f"\n`````\n{IMAGE}\n```\n"
    options = with_headers("a", "b")
    options["failing"]["settings"] = {evil: evil}
    change = options["change"]
    options["change"] = lambda text: change(text).replace(
        'api = "Practice shop"', f"api = {json.dumps(evil)}"
    )
    started = StartedCase(tmp_path / "case", database, NOWHERE, **options)
    (tmp_path / "case/logs").mkdir()
    (tmp_path / "case/logs/app.log").write_text(evil)
    replies = {T: (403, {"code": "permission_missing", evil: evil}, {evil: evil})}
    _, text = reported(TableApi(started, fails_with("a"), replies))
    assert "evil.test" in text
    assert "evil.test" not in outside_code(text) and "<" not in outside_code(text)
    assert "](" not in outside_code(text) and "http" not in outside_code(text)


def test_the_report_says_what_could_not_be_hidden_reliably(table):
    damaged = '{"password": "made-up"x, "id": 1}'
    api = table(fails_with("a"))
    api.replies[T] = (403, {"code": "permission_missing", "log": damaged})
    save_sources(api.started.database, api.started.case_id, [("logs/a`b.log", f"one\n{damaged}")])
    content, text = reported(api)
    assert content["left_out"] == ["a reply", "logs/a`b.log"]
    assert "could not be hidden reliably" in outside_code(text)
    assert "a`b" not in outside_code(text) and "made-up" not in text


def test_a_report_without_damaged_text_does_not_speak_of_it(table):
    content, text = reported(table(fails_with("a")))
    assert content["left_out"] == [] and "hidden reliably" not in text


@pytest.mark.parametrize("text", ["", "```", "a\n````\nb", "`` ` `````` `", "~~~"])
def test_a_code_block_cannot_be_ended_by_what_is_in_it(text):
    assert outside_code(f"before\n{block(text)}\nafter") == "before\nafter"


@pytest.mark.covers("SE-38")
@pytest.mark.parametrize("is_built", [True, False], ids=["report saved", "report not built yet"])
def test_a_token_that_was_put_into_the_database_is_left_out(table, is_built):
    api = table(fails_with("a"))
    database = api.started.database
    token = "eyJhbGciOiJub25l.eyJtYWRlIjoidXAifQ.bWFkZS11cA"
    if is_built:
        reported(api)
        (saved,) = database.select("reports")
        text = f'{saved["markdown"].text}\n{token}\n"api_key": "made-up-word"\n'
        text += '"/settings/password" = "made-up-word"\n'
        # The table has no `id`, so the row is written directly, as such a person would.
        database._connection.execute("UPDATE reports SET markdown = ?", [text])
    else:
        api.started.runner.check_start()
        database.update("cases", 1, state="stopped", stop_reason="x", name=Hidden(token))
        row = {"path": Hidden("/settings/password"), "working_value": Hidden('"made-up-word"')}
        database.update("differences", 1, **row)
        for request in database.select("requests"):
            reply = json.loads(request["response_json"].text)
            reply["body"] = {"token": "made-up-word", "text": f"see {token}"}
            database.update("requests", request["id"], response_json=Hidden(json.dumps(reply)))
    shown = report_as_shown(database)
    assert "# Report of case 1" in shown and shown.count("looks like a secret") >= 3
    assert "eyJ" not in shown and "made-up-word" not in shown
    if not is_built:  # the web page will read this
        content = database.select("reports")[0]["content_json"].text
        assert "eyJ" not in content and "made-up-word" not in content


def report_as_shown(database) -> str:
    """What `whodiffit report 1` prints, in its own process, without any credential."""
    database._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    code = (
        "import contextlib, sys\nfrom whodiffit import cli, db\n"
        "database = db.Database(db.connect(db.LocalFiles().database))\n"
        "cli.open_database = lambda: contextlib.nullcontext(database)\n"  # the test has the lock
        "sys.argv = ['whodiffit', 'report', '1']\ncli.main()"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_the_smallest_verified_cause_is_the_result():
    sizes = {1: [1, 2], 2: [1], 3: [2]}
    causes = [{"id": i, "label": "Verified", "differences": d} for i, d in sizes.items()]
    assert [each["id"] for each in verified({"causes": causes})] == [2, 3, 1]


def test_long_replies_and_long_lists_are_cut():
    shown = indented(json.dumps({"text": "x" * 10_000}))
    assert len(shown) < 4_100 and shown.endswith("characters in all)")
    assert listed([[1], [2, 3]]) == "1, 2 with 3"


def test_a_long_list_names_every_set_in_few_words():
    """docs/TEST_ENGINE.md section 7.2: the report lists what was not reached."""
    pairs = [[a, b] for a in range(1, 41) for b in range(a + 1, 41)]
    shown = listed([[1], [3], *(pair for pair in pairs if pair != [1, 5])])
    assert shown.startswith("1, 3, 1 with each of 2 to 4, 1 with each of 6 to 40, 2 with each of")
    assert shown.endswith("38 with each of 39 to 40, 39 with 40") and len(shown) < 1_100
    shown = listed([[1, 2], *(pair for pair in pairs if pair[0] > 1)])
    assert shown.startswith("1 with 2, 2 with each of 3 to 40, 3 with each of 4 to 40")


@pytest.mark.parametrize(
    ("names", "cause", "is_said"),
    [
        ("a", "a", False),
        ("ab", "a", False),
        ("abc", "abc", False),
        ("abcd", "a", True),
        ("abcd", "bd", True),
    ],
)
def test_larger_combinations_are_named_only_if_there_were_any_left(table, names, cause, is_said):
    """With all of three causes needed, making the set smaller tries the pairs too."""
    content, text = reported(table(fails_with(cause), names))
    assert content["not_explored"]["larger_sets"] == is_said
    assert ("Larger combinations of differences were not all tried." in text) == is_said


# --- The commands


def test_a_case_without_a_report_says_why(table):
    api = table(fails_with("a"))
    api.started.database.update("cases", 1, state="refused")
    for number, words in ((1, "refused before it started"), (7, "There is no case 7.")):
        api.started.database._connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        code = (
            "import contextlib, sys\nfrom whodiffit import cli, db\n"
            "database = db.Database(db.connect(db.LocalFiles().database))\n"
            "cli.open_database = lambda: contextlib.nullcontext(database)\n"
            f"sys.argv = ['whodiffit', 'report', '{number}']\ncli.main()"
        )
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        assert done.returncode == 1 and words in done.stderr


def test_the_report_is_saved_once_and_only_shown_after_that(table):
    api = table(fails_with("a"))
    content, text = reported(api)
    assert markdown_of(content) == text
    with pytest.raises(Exception, match="UNIQUE"):
        save_report(api.started.database, 1)


def test_run_without_the_agent_must_be_asked_for(tmp_path):
    done = subprocess.run([COMMAND, "run", str(tmp_path)], capture_output=True, text=True)
    assert done.returncode == 1 and "Add --no-ai" in done.stderr

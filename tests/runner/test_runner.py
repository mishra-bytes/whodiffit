"""Starting checks, and repair and break tests (docs/TEST_ENGINE.md sections 3 to 6)."""

import json
from collections import Counter
from contextlib import suppress
from dataclasses import replace
from itertools import groupby

import pytest
from made_up_case import setups
from practice_shop import (
    DEVELOPMENT,
    LATE,
    SHORT,
    allowed_to_create,
    case_of,
    creating,
    practice_shop,
    region_of,
    states,
)
from settings_api import settings_case
from small_server import SmallServer, reply
from started_case import REGION, with_change
from table_api import TableApi, with_headers

from practice_api.launcher import PracticeApi
from whodiffit.redact import SecretFound
from whodiffit.runner.checks import HiddenReply
from whodiffit.runner.guard import Planned
from whodiffit.runner.proof import work_out
from whodiffit.runner.runner import THROWN_OUT, CaseStopped, asked_wait, in_order

NOWHERE = "http://127.0.0.1:9"
P, T, U = "pass", "target failure", "unclear"


def only_a(bad):
    return T if "a" in bad else P


def both(bad):
    return T if {"a", "b"} <= bad else P


def either(bad):
    return T if bad & {"a", "b"} else P


@pytest.fixture
def table(start):
    def make(answer, names="abc", replies=None, **options) -> TableApi:
        return TableApi(start(NOWHERE, **with_headers(*names) | options), answer, replies)

    return make


def answers_in_turn(*changes: tuple[int, str], answer=only_a):
    """Like `answer`, but reading number n, counted from 1, gives something else."""
    special, number = dict(changes), 0

    def turn(bad):
        nonlocal number
        number += 1
        return special.get(number, answer(bad))

    return turn


def saved_tests(api):
    return [
        (t["kind"], t["round"], t["state"], t["result"], t["valid"])
        for t in api.started.database.select("tests")
        if t["kind"] != "start"
    ]


def case_row(api):
    (case,) = api.started.database.select("cases", id=api.started.case_id)
    return case


# --- The starting checks


def test_both_setups_are_checked_eight_times(table):
    api = table(only_a)
    api.started.runner.check_start()
    assert api.sent == [("test", P)] * 8 + [("test", T)] * 8
    found = api.started.database.select("tests")
    assert [(t["kind"], t["state"], t["result"], t["valid"]) for t in found] == [
        ("start", "finished", P, 1),
        ("start", "finished", T, 1),
    ]


@pytest.mark.parametrize(
    ("wrong", "stops"), [((3,), False), ((3, 5), True), ((12,), False), ((9, 16), True)]
)
def test_one_misleading_reading_is_accepted_at_the_start(table, wrong, stops):
    api = table(answers_in_turn(*((number, U) for number in wrong)))
    if not stops:
        return api.started.runner.check_start()
    with pytest.raises(CaseStopped, match="expected results at the start"):
        api.started.runner.check_start()
    assert case_row(api)["state"] == "stopped"
    assert "at the start" in case_row(api)["stop_reason"]
    with pytest.raises(CaseStopped):
        api.started.runner.prove(api.cause("a"))
    assert len(api.sent) == 16


# --- One cause


def test_a_cause_is_tested_in_both_directions_twice(table):
    api = table(only_a)
    cause = api.cause("a")
    assert api.started.runner.prove(cause) == "Verified"
    good = [("repair", 1, P), ("break", 1, T), ("repair", 2, P), ("break", 2, T)]
    assert saved_tests(api) == [(kind, n, "finished", result, 1) for kind, n, result in good]
    repair = [("before", T)] * 3 + [("test", P)] * 3 + [("after", T)] * 3
    breaks = [("before", P)] * 3 + [("test", T)] * 3 + [("after", P)] * 3
    assert api.sent == (repair + breaks) * 2
    numbers = [row["repeat_number"] for row in api.started.rows()]
    assert numbers == [1, 2, 3] * 12


def test_a_cause_with_a_label_is_never_tested_again(table):
    api = table(only_a)
    runner = api.started.runner
    assert runner.prove(api.cause("b")) == "Ruled out"
    sent = len(api.sent)
    assert api.cause("b") == 1  # the same set of changes is the same cause
    assert runner.prove(api.cause("b")) == "Ruled out"
    assert len(api.sent) == sent == 18


@pytest.mark.covers("TE-06")
@pytest.mark.parametrize(
    ("answer", "names", "label", "words"),
    [
        (both, "a", "Unconfirmed", "It repairs the failing setup. It does not break"),
        (either, "a", "Unconfirmed", "It breaks the working setup. It does not repair"),
        (both, "ab", "Verified", "in both rounds"),
        (either, "ab", "Verified", "in both rounds"),
        (only_a, "bc", "Ruled out", "either direction"),
    ],
)
def test_the_label_of_a_given_cause(table, answer, names, label, words):
    api = table(answer)
    cause = api.cause(*names)
    assert api.started.runner.prove(cause) == label
    assert words in api.row(cause)["label_reason"]
    assert work_out(api.started.database, cause) == (label, api.row(cause)["label_reason"])


@pytest.mark.covers("TE-07")
def test_a_different_error_is_unclear_and_no_evidence(table):
    """Changing `a` alone gives an error of its own, in both setups."""
    api = table(lambda bad: U if ("a" in bad) != ("b" in bad) else only_a(bad))
    cause = api.cause("a")
    assert api.started.runner.prove(cause) == "Unconfirmed"
    assert [test[3] for test in saved_tests(api)] == [U, U]
    assert "its result is unclear" in api.row(cause)["label_reason"]


def test_a_cause_that_can_be_changed_in_one_direction_is_tested_in_that_one(tmp_path, start):
    """The region can be changed only in the failing setup."""
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        (unit,) = [u for u in started.runner.units if u.differences[0].path == REGION]
        cause = started.runner.add_cause([unit], "agent")
        assert started.runner.prove(cause) == "Unconfirmed"
    kinds = [test["kind"] for test in started.database.select("tests")]
    assert kinds == ["repair"]
    (row,) = started.database.select("causes")
    assert "The break test is not possible" in row["label_reason"]


def test_a_cause_that_cannot_be_changed_sends_nothing(table):
    api = table(only_a, **with_headers("a", "b", testable=("b",)))
    assert api.started.runner.prove(api.cause("a")) == "Not testable"
    assert api.sent == []


# --- When something goes wrong


@pytest.mark.covers("TE-08")
@pytest.mark.parametrize(
    ("first_wrong", "tests", "said"),
    [
        (1, [("repair", 1, "unfinished", None, 0)], "The repair test did not finish"),
        (7, [("repair", 1, "finished", P, 0)], "The repair test finished, but it is not valid"),
        (
            10,
            [("repair", 1, "finished", P, 1), ("break", 1, "unfinished", None, 0)],
            "The break test did not finish",
        ),
    ],
)
def test_the_case_stops_if_an_unchanged_setup_drifts(table, first_wrong, tests, said):
    drifted = [(number, U) for number in range(first_wrong, first_wrong + 9)]
    api = table(answers_in_turn(*drifted))
    cause, runner = api.cause("a"), api.started.runner
    with pytest.raises(CaseStopped, match="no longer gives its expected result"):
        runner.prove(cause)
    assert saved_tests(api) == tests
    assert api.row(cause)["label"] == "Unconfirmed"
    assert said in api.row(cause)["label_reason"]
    assert case_row(api)["state"] == "stopped"
    sent = len(api.sent)
    with pytest.raises(CaseStopped):
        api.cause("b")
    with pytest.raises(CaseStopped):
        runner.search_test("repair", runner.units)
    assert len(api.sent) == sent and list(runner.causes()) == [cause]


@pytest.mark.parametrize("interrupted", ["causes", "tests", "cases"])
@pytest.mark.parametrize("drifts", [True, False])
def test_an_end_that_is_interrupted_is_completed(table, monkeypatch, drifts, interrupted):
    """Such as with Ctrl-C while the last labels are saved."""
    drifted = [(number, U) for number in range(20, 29)] if drifts else []
    api = table(answers_in_turn(*drifted))
    runner, database = api.started.runner, api.started.database
    assert runner.search_test("repair", runner.units) == P
    cause = api.cause("a")
    api.cause("b")
    update, pressed = database.update, []

    def pressed_once(name, row, **values):
        is_end = "stop_reason" in values or values.get("state") == "finished" and name == "cases"
        is_last = is_end or "label" in values or values.get("invalid_reason") == THROWN_OUT
        if name == interrupted and is_last and not pressed:
            pressed.append(name)
            raise KeyboardInterrupt
        update(name, row, **values)

    if drifts:
        monkeypatch.setattr(database, "update", pressed_once)
        with pytest.raises((KeyboardInterrupt, CaseStopped)):
            runner.prove(cause)
    else:
        runner.prove(cause)
        monkeypatch.setattr(database, "update", pressed_once)
        with suppress(KeyboardInterrupt):
            runner.finish()
    assert pressed or (not drifts and interrupted == "tests")
    runner.give_up(KeyboardInterrupt())
    case = case_row(api)
    if drifts:
        assert case["state"] == "stopped" and "no longer gives" in case["stop_reason"]
        assert [test["valid"] for test in database.select("tests", kind="search")] == [0]
    elif pressed:
        assert (case["state"], case["stop_reason"]) == ("stopped", "The user stopped the program.")
    else:
        assert case["state"] == "finished"
    assert all(row["label"] for row in database.select("causes")) and runner.ended


@pytest.mark.covers("TE-08")
def test_a_finished_label_is_kept_when_the_case_stops(table):
    drifted = [(number, U) for number in range(37, 46)]
    api = table(answers_in_turn(*drifted))
    verified, later = api.cause("a"), api.cause("b")
    assert api.started.runner.prove(verified) == "Verified"
    with pytest.raises(CaseStopped):
        api.started.runner.prove(later)
    assert api.row(verified)["label"] == "Verified"
    assert api.row(later)["label"] == "Unconfirmed"


@pytest.mark.covers("TE-09")
@pytest.mark.parametrize("test_of_round_2", [22, 31])
def test_round_2_can_only_confirm(table, test_of_round_2):
    """Both tests of round 2 show the opposite of round 1, which alone would be Ruled out."""
    wrong = {22: T, 31: P}
    first = test_of_round_2
    api = table(answers_in_turn(*((n, wrong[first]) for n in range(first, first + 3))))
    cause = api.cause("a")
    assert api.started.runner.prove(cause) == "Unconfirmed"
    assert "The two rounds did not both work" in api.row(cause)["label_reason"]
    assert len(saved_tests(api)) == 4


@pytest.mark.covers("TE-10", "Rule 6")
def test_an_interrupted_round_2_is_unconfirmed(table):
    def interrupted(bad):
        if len(api.sent) == 23:
            raise KeyboardInterrupt
        return only_a(bad)

    api = table(interrupted)
    cause = api.cause("a")
    with pytest.raises(KeyboardInterrupt):
        api.started.runner.prove(cause)
    assert saved_tests(api)[-1] == ("repair", 2, "unfinished", None, 0)
    assert api.row(cause)["label"] == "Unconfirmed"
    assert "The user stopped the program" in api.row(cause)["label_reason"]


@pytest.mark.covers("TE-11")
def test_unclear_and_unfinished_have_different_reasons(table):
    unclear = table(lambda bad: U if bad == {"b", "c"} else only_a(bad))
    cause = unclear.cause("a")
    unclear.started.runner.prove(cause)
    first = unclear.row(cause)["label_reason"]

    unclear.answer = answers_in_turn(*((number, U) for number in range(1, 10)))
    other = unclear.cause("a", "b")
    with pytest.raises(CaseStopped):
        unclear.started.runner.prove(other)
    second = unclear.row(other)["label_reason"]
    assert "finished, but its result is unclear" in first and "did not finish" not in first
    assert "did not finish" in second and "result is unclear" not in second


@pytest.mark.covers("TE-20", "Rule 6")
def test_nothing_is_verified_if_a_limit_is_reached_during_a_test(table):
    def with_limit(text):
        text = with_headers("a", "b", "c")["change"](text)
        return text.replace("[targets.working]", "[limits]\nrequests = 32\n\n[targets.working]")

    api = table(only_a, change=with_limit)
    cause = api.cause("a")
    with pytest.raises(CaseStopped, match="request limit"):
        api.started.runner.prove(cause)
    assert len(api.sent) == 32
    assert saved_tests(api)[-1] == ("break", 2, "unfinished", None, 0)
    assert api.row(cause)["label"] == "Unconfirmed"


# --- Changes on the server


def fault_case(start, name):
    file = DEVELOPMENT / name / "fault.toml"
    return file, case_of(file)


@pytest.mark.parametrize(
    ("name", "labels"),
    [
        (
            "case-001",
            {("/settings/orders_read",): "Verified", ("/settings/region",): "Ruled out"},
        ),
        (
            "case-002",
            {
                ("/request/headers/x-api-version", "/settings/region"): "Verified",
                ("/request/headers/x-api-version",): "Unconfirmed",
            },
        ),
        (
            "case-003",
            {
                ("/settings/orders_read", "/settings/shop_status"): "Verified",
                ("/settings/orders_read",): "Unconfirmed",
            },
        ),
    ],
)
def test_a_given_cause_gets_its_label_with_real_requests(tmp_path, start, name, labels):
    file, options = fault_case(start, name)
    with PracticeApi(file, tmp_path / "requests.jsonl") as api:
        started = start(api.address, **options)
        started.runner.check_start()
        found = {}
        for paths in labels:
            units = [u for u in started.runner.units if u.differences[0].path in paths]
            assert len(units) == len(paths)
            cause = started.runner.add_cause(units, "search")
            found[paths] = started.runner.prove(cause)
            (row,) = started.database.select("causes", id=cause)
            assert work_out(started.database, cause) == (row["label"], row["label_reason"])
        assert found == labels
        # Everything was put back, and each test had its own question.
        assert set(states(started)) == {"restored"}
        writes = [r for r in api.requests() if r["method"] == "PUT"]
        assert len(writes) % 2 == 0
    assert started.limits.held_for_undo() == (0, 0)


def region_cause(started) -> int:
    (unit,) = [u for u in started.runner.units if u.differences[0].path == REGION]
    return started.runner.add_cause([unit], "agent")


@pytest.mark.covers("TE-13")
def test_a_declined_round_2_is_unconfirmed(tmp_path, start):
    file, options = fault_case(start, "case-001")
    with PracticeApi(file, tmp_path / "requests.jsonl") as api:
        started = start(api.address, **options, answers=(True, True, True, True, True, False))
        (unit,) = [
            u for u in started.runner.units if u.differences[0].path == "/settings/orders_read"
        ]
        cause = started.runner.add_cause([unit], "search")
        assert started.runner.prove(cause) == "Unconfirmed"
        writes = [r for r in api.requests() if r["method"] == "PUT"]
        assert len(writes) == 4  # both tests of round 1, and nothing after the user said no
        questions = [text for text in started.shown if "A test in the" in text]
        assert len(questions) == 3
        (row,) = started.database.select("causes")
        assert "The user did not approve it" in row["label_reason"]
        assert started.runner.prove(started.runner.add_cause([unit], "search")) == "Unconfirmed"
        assert len(started.shown) == len(questions) + 3  # it is not asked again
        started.runner.check_start()  # saying no does not stop the case


def test_a_test_sends_no_more_than_the_user_approved(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        started.runner.prove(region_cause(started))
        sent = len(api.requests())
    (scope,) = started.database.select("approvals", kind="test")
    approved = json.loads(scope["scope_json"].text)
    assert sent <= approved["most_requests"]
    names = {request["template"] for request in approved["requests"]}
    assert names == {"tested", f"check {REGION}", f"apply {REGION}", f"undo {REGION}"}


def test_the_case_stops_if_a_change_may_still_be_in_place(tmp_path, start):
    with practice_shop(tmp_path, ("lost reply", LATE)) as api:
        started = start(api.address, change=with_change(timeout_seconds=SHORT))
        cause = region_cause(started)
        with pytest.raises(CaseStopped, match="blocked"):
            started.runner.prove(cause)
        assert states(started) == ["unknown"]
        (row,) = started.database.select("causes")
        assert row["label"] == "Unconfirmed"
        assert "A change could not be confirmed" in row["label_reason"]
        # Nothing was tested with a change that nobody could confirm.
        assert {r["purpose"] for r in started.rows()}.isdisjoint({"test", "after"})


def test_a_setting_that_is_not_as_in_the_case_does_not_stop_the_case(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        api.change_setting("cust-1002", "region", "asia")
        assert started.runner.prove(region_cause(started)) == "Unconfirmed"
        (row,) = started.database.select("causes")
        assert "did not have the value from the case file" in row["label_reason"]
        assert not any(r["method"] == "PUT" for r in api.requests())
        started.runner.check_start()


@pytest.mark.parametrize("problem", [KeyboardInterrupt, SecretFound])
def test_a_change_is_undone_if_the_test_is_stopped(tmp_path, start, problem):
    """By the user with Ctrl-C, or because a reply could not be hidden safely."""
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        send = started.sender.send

        def stopped(planned, **row):
            if row["purpose"] == "test":
                assert region_of(api) == "eu"
                raise problem("made-up-secret")
            return send(planned, **row)

        started.sender.send = stopped
        with pytest.raises(KeyboardInterrupt if problem is KeyboardInterrupt else CaseStopped):
            started.runner.prove(region_cause(started))
        assert region_of(api) == "us"
    assert states(started) == ["restored"]
    (test,) = started.database.select("tests")
    assert (test["state"], test["valid"]) == ("unfinished", 0)
    assert "made-up-secret" not in started.everything_saved()


@pytest.mark.covers("Rule 12")
def test_a_limit_during_a_change_leaves_enough_to_undo_it(tmp_path, start):
    file, options = fault_case(start, "case-001")
    change = options.pop("change")

    def with_limit(text):
        return change(text).replace(
            "[targets.working]", "[limits]\nrequests = 14\n\n[targets.working]", 1
        )

    with PracticeApi(file, tmp_path / "requests.jsonl") as api:
        started = start(api.address, change=with_limit, **options)
        (unit,) = [
            u for u in started.runner.units if u.differences[0].path == "/settings/orders_read"
        ]
        cause = started.runner.add_cause([unit], "search")
        with pytest.raises(CaseStopped, match="limit"):
            started.runner.prove(cause)
        assert states(started) == ["restored"]
        used = Counter(row["limit_used"] for row in started.rows())
        assert used == {"normal": 8, "reserve": 2}  # 6 of the 14 were held back
    (test,) = started.database.select("tests")
    assert (test["state"], test["valid"]) == ("unfinished", 0)


def test_items_of_the_tested_request_are_removed_after_every_reading(tmp_path, start):
    with allowed_to_create(tmp_path) as api:
        started = start(api.address, **creating())
        with pytest.raises(CaseStopped, match="expected results at the start"):
            started.runner.check_start()  # the failing setup may create orders too
        methods = [request["method"] for request in api.requests()]
        assert methods == ["POST", "GET", "DELETE", "GET"] * 16
        assert "sends at most" in started.shown[-1]
    assert states(started) == ["restored"] * 16


@pytest.mark.parametrize("number", [1, 8])  # also if the other seven readings were enough
def test_an_unsafe_reply_stops_the_case_after_the_item_is_removed(tmp_path, start, number):
    with allowed_to_create(tmp_path) as api:
        started = start(api.address, **creating())
        send, tested = started.sender.send, []

        def unsafe(planned, **row):
            sent = send(planned, **row)
            tested.extend([planned] if row["purpose"] == "test" else [])
            if row["purpose"] == "test" and len(tested) == number:
                raise SecretFound("made-up-secret")
            return sent

        started.sender.send = unsafe
        with pytest.raises(CaseStopped, match="could not be hidden safely"):
            started.runner.check_start()
        methods = [request["method"] for request in api.requests()]
        # settled, seen, removed, gone
        assert methods[-5:] == ["POST", "GET", "GET", "DELETE", "GET"]
        assert methods.count("POST") == number
    assert set(states(started)) == {"restored"}
    (test,) = started.database.select("tests")
    assert (test["state"], test["valid"]) == ("unfinished", 0)


def test_the_user_is_asked_only_once_about_an_item(tmp_path, start):
    asked = []
    with allowed_to_create(tmp_path, ("lost reply", LATE)) as api:
        started = start(
            api.address,
            timeout=SHORT,
            ask_text=lambda question: asked.append(question) or "",
            **creating(settling="", timeout=SHORT),
        )
        with pytest.raises(CaseStopped):
            started.runner.check_start()
    assert len(asked) == 1 and states(started) == ["unknown"]


def test_a_start_that_is_not_approved_stops_the_case(tmp_path, start):
    with allowed_to_create(tmp_path) as api:
        started = start(api.address, **creating(), answers=(True, True, True, False))
        with pytest.raises(CaseStopped, match="The user did not approve it"):
            started.runner.check_start()
        assert api.requests() == []


def test_manual_changes_come_first_so_nothing_waits_for_a_person(start):
    pair = setups()
    started = start(NOWHERE, working=pair[0], failing=pair[1])
    ordered = in_order(started.runner.units, started.plans["failing"]["manual"])
    assert ordered[0] == "/permissions/write" and REGION in ordered


def test_no_server_setting_waits_for_a_person_because_it_needs_a_new_credential(start):
    """`a` comes first by its path, and `m` is the one that the user changes."""
    times = {name: (0, 5, 'longest_effect_seconds = 0\naudit_log = "x"\n') for name in "am"}
    case = settings_case("am", times=times, manual="m")
    edit = case.pop("change")
    old, new = 'kind = "server"\n', 'kind = "server"\nnew_credential = true\n'
    started = start(NOWHERE, change=lambda text: edit(text).replace(old, new), **case)
    ordered = in_order(started.runner.units, started.plans["failing"]["manual"])
    assert ordered == ["/settings/m", "/settings/a"]


# --- When the API limits the rate


LIMITED = (429, {"code": "slow_down"})


def limited(table, times, asks, **options):
    waits = []
    replies = {"limited": (*LIMITED, {} if asks is None else {"retry-after": asks})}
    answer = answers_in_turn(*((number, "limited") for number in times))
    api = table(answer, replies=replies, sleep=waits.append, **options)
    return api, waits


def test_a_rate_limit_is_waited_for_and_is_not_a_reading(table):
    api, waits = limited(table, (2, 5, 6), "7")
    cause = api.cause("a")
    assert api.started.runner.prove(cause) == "Verified"
    assert waits == [7, 7, 7]
    assert len(api.sent) == 39
    without = [row for row in api.started.rows() if row["result"] is None]
    assert len(without) == 3


@pytest.mark.parametrize(
    ("times", "asks", "words"),
    [((1, 2, 3, 4), "1", "after three waits"), ((1,), None, "did not say how long")],
)
def test_the_case_stops_if_the_rate_limit_does_not_end(table, times, asks, words):
    api, waits = limited(table, times, asks)
    with pytest.raises(CaseStopped, match=words):
        api.started.runner.prove(api.cause("a"))
    assert len(waits) == len(times) - 1


@pytest.mark.covers("TE-18", "Rule 12")
def test_a_wait_that_is_too_long_stops_the_case_without_the_reserve(tmp_path, start):
    """The setting is changed. It is undone, and the time for that is not used for waiting."""
    waits = []
    with practice_shop(tmp_path) as api:
        started = start(api.address, sleep=waits.append)
        send, reserve = started.sender.send, started.limits

        def limited_send(planned, **row):
            sent = send(planned, **row)
            if row["purpose"] == "test":
                content = {"status": 429, "headers": {"retry-after": str(asks())}, "body": {}}
                hidden = started.access.hider.hide_json(content)
                return type(sent)(sent.request_id, HiddenReply(429, hidden))
            return sent

        def asks():  # fits only if the time held back for undoing is used too
            return int(reserve.seconds_left() + reserve.held_for_undo()[1] / 2)

        started.sender.send = limited_send
        with pytest.raises(CaseStopped, match="longer than the time that was left"):
            started.runner.prove(region_cause(started))
        assert waits == []
        assert states(started) == ["restored"]
        used = [name for name, _ in groupby(row["limit_used"] for row in started.rows())]
        assert used == ["normal", "reserve"]


def test_a_rate_limit_can_be_the_failure_itself(table):
    """Then it is a reading like any other, and nothing is waited for."""

    def change(text):
        text = with_headers("a", "b", "c")["change"](text)
        return text.replace("status = 403", "status = 429")

    pair = with_headers("a", "b", "c")
    pair["failing"]["response"] = {"status": 429, "body": {"code": "permission_missing"}}
    api = table(
        only_a,
        change=change,
        failing=pair["failing"],
        replies={T: (429, {"code": "permission_missing"}, {"retry-after": "9"})},
    )
    assert api.started.runner.prove(api.cause("a")) == "Verified"


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("0", 0),
        ("120", 120),
        ("Thu, 01 Jan 1970 00:02:00 GMT", 20),
        ("Thu, 01 Jan 1970 00:00:10 GMT", 0),
        ("soon", None),
        ("-5", None),
        ("1.5", None),
        ("١٢", None),
        (["1", "2"], None),
        (None, None),
    ],
)
def test_the_wait_that_a_reply_asks_for(start, text, seconds):
    hider = start(NOWHERE).access.hider
    headers = {} if text is None else {"retry-after": text}
    reply = HiddenReply(429, hider.hide_json({"status": 429, "headers": headers, "body": {}}))
    assert asked_wait(reply, now=100) == seconds


def test_a_rate_limit_is_waited_for_before_the_item_is_searched(start):
    """A search during the limit would be refused too, and that would block the target."""
    limited = reply(b'{"code": "slow_down"}', "429 Too Many Requests", "retry-after: 30\r\n")
    none, waits = reply(b'{"orders": []}'), []
    with SmallServer() as server:
        started = start(server.address, **creating(), sleep=waits.append)
        server.replies = [limited, lambda: iter([none if waits else limited]), none]
        test = started.approve_test("tested", "find item", "remove item")
        sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
        assert sent.reply.status == 429
    assert [wait for wait in waits if wait] == [30]
    assert states(started) == ["restored"]


@pytest.mark.parametrize(
    ("asked", "waited"), [(["30"], [30]), (["4000"], []), (["30", "4000"], [30])]
)
def test_a_rate_limit_is_waited_for_once_and_only_if_it_fits(tmp_path, start, asked, waited):
    waits, left = [], list(asked)
    with allowed_to_create(tmp_path) as api:
        started = start(api.address, **creating(), sleep=waits.append)
        send = started.sender.send

        def limited(planned, **row):
            sent = send(planned, **row)
            if planned.template != "tested" or not left:
                return sent
            headers = {"retry-after": left.pop(0)}
            content = {"status": 429, "headers": headers, "body": {"code": "slow"}}
            return replace(sent, reply=HiddenReply(429, started.access.hider.hide_json(content)))

        started.sender.send = limited
        if "4000" not in asked:
            started.runner._start("working")
        else:
            with pytest.raises(CaseStopped, match="longer than the time that was left"):
                started.runner._start("working")
    assert [wait for wait in waits if wait] == waited
    assert set(states(started)) == {"restored"}


def test_the_start_goes_on_after_the_user_settled_a_lost_reply(tmp_path, start):
    """The items of earlier readings are gone already, so nothing had to be undone early."""
    with allowed_to_create(tmp_path, *[("normal", 0)] * 2, ("lost reply", LATE)) as api:
        options = creating(settling="", timeout=SHORT)
        started = start(
            api.address, timeout=SHORT, ask_text=lambda question: "the audit log", **options
        )
        started.runner._start("working")
    (test,) = started.database.select("tests")
    assert (test["state"], test["valid"], test["result"]) == ("finished", 1, P)
    assert set(states(started)) == {"restored"}


FAILED_CHECK = {"limited": 429, "error": 500}


@pytest.mark.parametrize("status", FAILED_CHECK.values(), ids=FAILED_CHECK)
def test_a_check_that_fails_is_not_called_a_wrong_value(tmp_path, start, status):
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        send = started.sender.send

        def failing(planned, **row):
            sent = send(planned, **row)
            is_check = planned.template == f"check {REGION}"
            return replace(sent, reply=HiddenReply(status)) if is_check else sent

        started.sender.send = failing
        assert started.runner.prove(region_cause(started)) == "Unconfirmed"
        assert not any(r["method"] == "PUT" for r in api.requests())
    (row,) = started.database.select("causes")
    assert "or its check gave no clear answer" in row["label_reason"]


@pytest.mark.parametrize("purpose", ["read_original", "confirm_applied"])
def test_an_unsafe_check_stops_the_case(tmp_path, start, purpose):
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        send, unsafe = started.sender.send, []

        def leaking(planned, **row):
            sent = send(planned, **row)
            if row["purpose"] == purpose:
                unsafe.append(planned)
                raise SecretFound("made-up-secret")
            return sent

        started.sender.send = leaking
        with pytest.raises(CaseStopped, match="could not be hidden safely"):
            started.runner.prove(region_cause(started))
        assert len(unsafe) == 1 and region_of(api) == "us"
    (test,) = started.database.select("tests")
    assert "could not be hidden safely" in test["invalid_reason"]


def test_a_second_cause_can_be_added_if_a_value_is_a_list(start):
    options = with_headers("a", "b")
    options["working"]["settings"] = {"regions": ["us", "eu"]}
    options["failing"]["settings"] = {"regions": ["us"]}
    runner = start(NOWHERE, **options).runner
    causes = [runner.add_cause([unit], "search") for unit in runner.units]
    assert causes == [1, 2, 3]
    assert [runner.add_cause([unit], "search") for unit in runner.units] == causes

"""Environments where leftovers are safe. Every reading still starts from the same conditions."""

import json
from dataclasses import replace

import pytest
from practice_shop import (
    FAULT,
    SHORT,
    UNIQUE,
    disposable,
    practice_shop,
    region_of,
    reset_with,
    states,
)
from started_case import REGION

from whodiffit.case import CaseError
from whodiffit.runner.checks import HiddenReply
from whodiffit.runner.guard import Refused
from whodiffit.runner.runner import CaseStopped

NOWHERE = "http://127.0.0.1:9"


def region_cause(started) -> int:
    (unit,) = [u for u in started.runner.units if u.differences[0].path == REGION]
    return started.runner.add_cause([unit], "agent")


def failing_region(folder, *writes):
    """Orders are refused because of the region, and it is the failing customer's only problem."""
    text = FAULT.read_text().replace('"setting.region" =', '"setting.other" =')
    text = text.replace("setting.orders_read", "setting.region").replace(
        '"setting.region" = [true, false]', '"setting.region" = ["eu", "us"]'
    )
    text = text.replace('{ "setting.region" = false }', '{ "setting.region" = "us" }')
    text = text.replace('{ "setting.region" = true }', '{ "setting.region" = "eu" }')
    return practice_shop(folder, *writes, fault=text)


def test_each_request_has_its_own_name_and_nothing_is_removed(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = start(api.address, **disposable(UNIQUE))
        assert "It is thrown away every night." in "".join(started.shown)
        started.runner.check_start()
        sent = api.requests()
    assert [request["method"] for request in sent] == ["POST"] * 16
    markers = {json.loads(request["body"])["marker"] for request in sent}
    assert len(markers) == 16 and all(marker.startswith("whodiffit-") for marker in markers)
    # Each name was saved before it was sent.
    saved = [json.loads(row["request_json"].text)["body"]["marker"] for row in started.rows()]
    assert set(saved) == markers
    assert states(started) == []


def test_every_reading_starts_with_a_reset(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = start(api.address, **disposable(reset_with()))
        started.runner.check_start()
        assert [request["method"] for request in api.requests()] == ["PUT", "POST"] * 16
    purposes = [row["purpose"] for row in started.rows()]
    assert purposes == ["cleanup", "test"] * 16


@pytest.mark.covers("Rule 2")
def test_the_tests_of_such_a_case_need_an_approval(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = start(api.address, **disposable(reset_with()))
        for template in ("tested", "reset"):
            with pytest.raises(Refused, match="not approved"):
                started.send("failing", template)
        test = started.approve_test("tested")
        started.send("failing", test_id=test)
        with pytest.raises(Refused, match="not in the approved test"):
            started.send("failing", "reset", test_id=test)
        assert [request["method"] for request in api.requests()] == ["POST"]
        started = start(api.address, **disposable(UNIQUE), answers=(True, True, True, False))
        with pytest.raises(CaseStopped, match="did not approve"):
            started.runner.check_start()
        assert len(api.requests()) == 1


@pytest.mark.parametrize("way", [UNIQUE, reset_with()], ids=["unique", "reset"])
def test_a_repair_test_works_in_such_a_case(tmp_path, start, way):
    with failing_region(tmp_path) as api:
        started = start(api.address, **disposable(way))
        cause = region_cause(started)
        assert started.runner.prove(cause) == "Unconfirmed"  # only one direction can be changed
        (test,) = started.database.select("tests")
        assert (test["result"], test["valid"]) == ("pass", 1)
        assert region_of(api) == "us"
        sent = len(api.requests()) - 1
    (scope,) = started.database.select("approvals", kind="test")
    assert sent <= json.loads(scope["scope_json"].text)["most_requests"]


def test_a_reset_that_puts_the_change_back_is_noticed(tmp_path, start):
    """Otherwise the change would seem to make no difference."""
    with failing_region(tmp_path) as api:
        started = start(api.address, **disposable(reset_with("region", '"us"')))
        cause = region_cause(started)
        assert started.runner.prove(cause) == "Unconfirmed"
        (test,) = started.database.select("tests")
        assert (test["state"], test["valid"]) == ("unfinished", 0)
        assert "The reset also put back a setting" in test["invalid_reason"]
        assert region_of(api) == "us"
    assert states(started) == ["restored"]


def test_a_change_may_not_remove_the_new_name_of_each_request(start):
    options = disposable(UNIQUE)
    options["failing"]["request"]["body"] = {"item": "mug", "name": "{marker}"}
    change = options["change"]
    added = '\n[[changes]]\nkind = "request"\npath = "/request/body/name"\n'
    with pytest.raises(Refused, match="would remove {marker}"):
        start(NOWHERE, **options | {"change": lambda text: change(text) + added})


def test_a_failed_look_after_the_readings_is_not_blamed_on_the_reset(tmp_path, start):
    with failing_region(tmp_path) as api:
        started = start(api.address, **disposable(reset_with()))
        send, tested = started.sender.send, []

        def failing(planned, **row):
            sent = send(planned, **row)
            tested.extend([planned] if row["purpose"] == "test" else [])
            is_look = row["purpose"] == "confirm_applied" and tested
            return replace(sent, reply=HiddenReply(500)) if is_look else sent

        started.sender.send = failing
        assert started.runner.prove(region_cause(started)) == "Unconfirmed"
    (test,) = started.database.select("tests")
    assert "could not show that a changed setting was still in place" in test["invalid_reason"]
    assert states(started) == ["restored"]


@pytest.mark.parametrize("does", ["refused", "lost reply"])
def test_the_case_stops_if_a_reset_does_not_work(tmp_path, start, does):
    way = reset_with().replace("timeout_seconds = 5", f"timeout_seconds = {SHORT}")
    with practice_shop(tmp_path, (does, 2 * SHORT)) as api:
        started = start(api.address, **disposable(way))
        with pytest.raises(CaseStopped, match="A reset did not work"):
            started.runner.check_start()
        assert [request["method"] for request in api.requests()] == ["PUT"]


def test_a_request_without_a_good_reply_is_waited_for_before_the_reset(tmp_path, start):
    """All failing readings are errors, and an error does not prove that nothing happened."""
    waits = []
    with practice_shop(tmp_path) as api:
        started = start(api.address, **disposable(reset_with(longest=4)), sleep=waits.append)
        started.runner.check_start()
    assert [wait for wait in waits if wait] == [4] * 8


@pytest.mark.parametrize(
    ("way", "words"),
    [
        ("", "say how each reading avoids"),
        (f"{UNIQUE}\n{reset_with()}", "say how each reading avoids"),
        (reset_with().replace('"PUT"', '"GET"'), "a reset must change something"),
        (reset_with().replace("longest_effect_seconds = 0", ""), "longest_effect_seconds"),
        (reset_with().replace("wait_seconds = 0", ""), "wait_seconds"),
    ],
    ids=["neither", "both", "only reads", "no longest time", "no waiting time"],
)
def test_a_case_that_does_not_say_how_readings_stay_the_same_is_refused(start, way, words):
    with pytest.raises(CaseError, match=words):
        start(NOWHERE, **disposable(way))


@pytest.mark.parametrize("role", ["working", "failing"])
def test_a_unique_name_must_be_in_the_tested_request(start, role):
    options = disposable(UNIQUE)
    options[role]["request"]["body"].pop("marker")
    with pytest.raises(CaseError, match="must contain {marker}"):
        start(NOWHERE, **options)


def test_the_two_parts_must_fit_together(start):
    options = disposable(UNIQUE)
    change = options.pop("change")
    with pytest.raises(CaseError, match="`disposable` is needed"):
        start(
            NOWHERE,
            change=lambda text: change(text).replace(
                '"anything, in a disposable environment"', '"nothing"'
            ),
            **options,
        )

"""The real program, stopped by force at each moment in docs/TESTING.md section 3.1.

Each test asks the practice API what is really changed, and then starts whodiffit again.
"""

import json
import time

import httpx2
import pytest
from practice_shop import allowed_to_create, creating, practice_shop, region_of
from started_case import TOKENS, StartedCase
from stop_by_force import stop_by_force, stop_by_force_when

from whodiffit.case import load_case
from whodiffit.db import open_database
from whodiffit.runner.changes import check_restored, leftovers
from whodiffit.runner.guard import Blocked

CHANGE_AND_UNDO = """
from pathlib import Path
from practice_shop import change_region
from started_case import StartedCase
from whodiffit.db import open_database
with open_database() as database:
    started = StartedCase(Path({folder!r}), database, {address!r})
    change_region(started)
    started.changes.undo_all()
"""
CREATE_AND_REMOVE = """
from pathlib import Path
from practice_shop import CREATING, creating
from started_case import StartedCase
from whodiffit.db import open_database
from whodiffit.runner.guard import Planned
with open_database() as database:
    started = StartedCase(Path({folder!r}), database, {address!r}, **creating(settling=""))
    test = started.approve_test(*CREATING)
    started.changes.send_tested(Planned("failing"), test, purpose="test")
"""
RECORD = "whodiffit.runner.changes:Changes._record"
SAVE = "whodiffit.runner.changes:Changes._save"
EXCHANGE = "whodiffit.runner.http:exchange"

# (moment, function, before or after, which call, state after the restart)
CHANGE_MOMENTS = [
    ("before the record", RECORD, "before", 1, None),
    ("after the record", RECORD, "after", 1, "recorded"),
    ("change 1: before `attempted`", SAVE, "before", 1, "recorded"),
    ("change 2: after `attempted`", SAVE, "after", 1, "unknown"),
    ("change 4: after the reply", EXCHANGE, "after", 2, "unknown"),
    ("change 4: before `applied`", SAVE, "before", 2, "unknown"),
    ("undo 1: before `undoing`", SAVE, "before", 3, "applied"),
    ("undo 2: after `undoing`", SAVE, "after", 3, "unknown"),
    ("undo 4: after the reply", EXCHANGE, "after", 4, "unknown"),
    ("undo 4: before `restored`", SAVE, "before", 4, "unknown"),
    ("after `restored`", SAVE, "after", 4, "restored"),
]
ITEM_MOMENTS = [
    ("before the record", RECORD, "before", 1, None),
    ("item 1: before `attempted`", SAVE, "before", 1, "recorded"),
    ("item 2: after `attempted`", SAVE, "after", 1, "unknown"),
    ("item 4: after the reply", EXCHANGE, "after", 1, "unknown"),
    ("item 4: before `applied`", SAVE, "before", 2, "unknown"),
    ("cleanup 1: before `undoing`", SAVE, "before", 3, "applied"),
    ("cleanup 2: after `undoing`", SAVE, "after", 3, "unknown"),
    ("cleanup 4: after the reply", EXCHANGE, "after", 3, "unknown"),
    ("cleanup 4: before `restored`", SAVE, "before", 4, "unknown"),
    ("after `restored`", SAVE, "after", 4, "restored"),
]


def by_name(value):
    return value if isinstance(value, str) and " " in value else None


def assert_safe_after_the_crash(folder, api, options, state, put_back):
    """Everything that TESTING.md asks for after a restart."""
    ours = [r for r in api.requests() if ["user-agent", "whodiffit"] in r["headers"]]
    with open_database() as database:
        (case,) = database.select("cases")
        assert case["state"] == "stopped"
        (test,) = database.select("tests")
        assert (test["state"], test["valid"]) == ("unfinished", 0)
        assert database.used(case["id"])[0] >= len(ours)  # what was reserved stays counted
        changes = database.select("changes")
        assert [change["state"] for change in changes] == ([] if state is None else [state])
        if state in (None, "restored"):
            StartedCase(folder, database, api.address, **options)  # it is not blocked
            return
        with pytest.raises(Blocked, match="whodiffit restore 1"):
            StartedCase(folder, database, api.address, **options)
        (left,) = leftovers(database, 1)
        assert json.loads(left["undo_steps"].text).keys() >= {"setup", "change", "check"}

        def restore(*texts):
            answers = iter(texts)
            results = check_restored(
                load_case(folder), 1, database, TOKENS, lambda _: True, lambda _: next(answers, "")
            )
            return list(results.values())

        put_back()
        if state == "unknown":  # a normal value does not settle it
            assert restore() == [False]
            with pytest.raises(Blocked):
                StartedCase(folder, database, api.address, **options)
        assert restore("the audit log of the shop", "op-1") == [True]
        StartedCase(folder, database, api.address, **options)


def put_region_back(api):
    return lambda: api.change_setting("cust-1002", "region", "us")


def remove_orders(api):
    def remove():
        address = f"{api.address}/v1/customers/cust-1002/orders"
        with httpx2.Client(
            trust_env=False, headers={"authorization": "Bearer made-up-token-for-1002"}
        ) as client:
            for order in client.get(address).json()["orders"]:
                if order["id"] != "ord-1":
                    client.delete(f"{address}/{order['id']}")

    return remove


@pytest.mark.covers("Rule 3", "Rule 5")
@pytest.mark.parametrize(
    ("moment", "function", "when", "call", "state"), CHANGE_MOMENTS, ids=by_name
)
def test_a_crash_while_a_setting_is_changed(tmp_path, moment, function, when, call, state):
    folder = tmp_path / "case"
    with practice_shop(tmp_path) as api:
        program = CHANGE_AND_UNDO.format(folder=str(folder), address=api.address)
        stop_by_force(program, function, when, call)
        if region_of(api) != "us":  # it is really changed, so it must be blocked
            assert state not in (None, "recorded", "restored")
        assert_safe_after_the_crash(folder, api, {}, state, put_region_back(api))


@pytest.mark.covers("Rule 3", "Rule 5")
@pytest.mark.parametrize(("moment", "function", "when", "call", "state"), ITEM_MOMENTS, ids=by_name)
def test_a_crash_while_an_item_exists(tmp_path, moment, function, when, call, state):
    folder = tmp_path / "case"
    with allowed_to_create(tmp_path) as api:
        program = CREATE_AND_REMOVE.format(folder=str(folder), address=api.address)
        stop_by_force(program, function, when, call)
        options = creating(settling="")
        assert_safe_after_the_crash(folder, api, options, state, remove_orders(api))


@pytest.mark.covers("Rule 3", "Rule 4", "Rule 5")
@pytest.mark.parametrize("does", ["lost reply", "never"])
@pytest.mark.parametrize("number", [1, 2], ids=["change 3", "undo 3"])
def test_a_crash_before_the_reply_to_a_change(tmp_path, number, does):
    """The request arrived, and the practice API holds back its reply."""
    folder = tmp_path / "case"
    held = [("normal", 0)] * (number - 1) + [(does, 4)]
    with practice_shop(tmp_path, *held) as api:
        program = CHANGE_AND_UNDO.format(folder=str(folder), address=api.address)
        stop_by_force_when(program, lambda: received(api, "PUT") == number)
        arrived = [r for r in api.requests() if r["method"] == "PUT"][-1]["at"]
        with open_database() as database:  # the record is earlier than the request
            (change,) = database.select("changes")
            assert change["updated_at"] < arrived
            assert change["original_value"].text == '"us"'
        assert_safe_after_the_crash(folder, api, {}, "unknown", put_region_back(api))


@pytest.mark.covers("Rule 3", "Rule 4", "Rule 5")
@pytest.mark.parametrize("does", ["lost reply", "never"])
@pytest.mark.parametrize("number", [1, 2], ids=["item 3", "cleanup 3"])
def test_a_crash_before_the_reply_about_an_item(tmp_path, number, does):
    folder = tmp_path / "case"
    held = [("normal", 0)] * (number - 1) + [(does, 4)]
    with allowed_to_create(tmp_path, *held) as api:
        program = CREATE_AND_REMOVE.format(folder=str(folder), address=api.address)
        stop_by_force_when(program, lambda: received(api, "POST", "DELETE") == number)
        time.sleep(0.05)
        options = creating(settling="")
        assert_safe_after_the_crash(folder, api, options, "unknown", remove_orders(api))


def received(api, *methods) -> int:
    return sum(request["method"] in methods for request in api.requests())

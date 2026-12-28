"""Making, confirming and undoing changes, and the block on a target that is still changed."""

import json
import sqlite3
import time
from contextlib import contextmanager
from functools import partial

import pytest
from made_up_case import setups
from practice_shop import (
    CREATING,
    FAULT,
    LATE,
    SHORT,
    allowed_to_create,
    change_region,
    creating,
    practice_shop,
    region_of,
    states,
)
from small_server import SmallServer, reply
from started_case import REGION, TOKENS, with_change

from whodiffit.case import CaseError
from whodiffit.db import open_database
from whodiffit.limits import LimitReached
from whodiffit.redact import SecretFound
from whodiffit.runner.changes import NotAsExpected, reserve_for
from whodiffit.runner.guard import Blocked, Planned, Refused

# --- Making and undoing


@pytest.mark.covers("Rule 3")
def test_a_setting_is_changed_and_put_back(tmp_path, start, database):
    saved_at_each_change = []
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        send = started.sender.send

        def watched(planned, **row):
            if planned.template.startswith(("apply", "undo")):
                (change,) = database.select("changes")
                saved_at_each_change.append((change["state"], change["original_value"].text))
                steps = change["undo_steps"].text
                assert '"undo"' in steps and "Bearer [CUSTOMER_B_TOKEN]" in steps
                assert "literal" not in steps  # hidden once, and not a second time
            return send(planned, **row)

        started.sender.send = watched
        assert change_region(started)
        assert region_of(api) == "eu"
        assert states(started) == ["applied"]
        assert started.changes.undo_all()
        assert region_of(api) == "us"
    assert saved_at_each_change == [("attempted", '"us"'), ("undoing", '"us"')]
    assert states(started) == ["restored"]
    purposes = [row["purpose"] for row in started.rows()]
    assert purposes == ["read_original", "apply", "confirm_applied", "undo", "confirm_restored"]
    assert [row["limit_used"] for row in started.rows()] == ["normal"] * 3 + ["reserve"] * 2
    assert started.limits.held_for_undo() == (0, 0)
    start(api.address)  # nothing is blocked


def test_a_setting_with_another_value_than_in_the_case_is_not_touched(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        api.change_setting("cust-1002", "region", "asia")
        with pytest.raises(NotAsExpected):
            change_region(started)
        assert region_of(api) == "asia"
    assert states(started) == []


@pytest.mark.covers("TE-17")
def test_a_change_whose_undo_does_not_fit_is_refused(tmp_path, start):
    def few(text):
        return text.replace("[targets.working]", "[limits]\nrequests = 5\n\n[targets.working]", 1)

    with practice_shop(tmp_path) as api:
        started = start(api.address, change=few)
        with pytest.raises(LimitReached):
            change_region(started)
        assert api.requests() == []
    assert states(started) == []


@pytest.mark.parametrize(
    "writes",
    [[], [("error but done", 0)], [("lost reply", LATE)], [("normal", 0), ("lost reply", LATE)]],
)
def test_undoing_never_needs_more_than_its_reserve(tmp_path, start, writes):
    settling = with_change(longest_effect_seconds=LATE, timeout_seconds=SHORT, most_checks=3)
    with practice_shop(tmp_path, *writes) as api:
        started = start(api.address, change=settling)
        change_region(started)
        assert started.changes.undo_all()
        assert region_of(api) == "us"
    used = [row for row in started.rows() if row["limit_used"] == "reserve"]
    (definition,) = [c for c in started.case.rules.changes if c.kind == "server"]
    assert len(used) <= reserve_for(definition)[0]


# --- Stopped by the user


def test_a_change_stopped_in_the_middle_stays_blocked(tmp_path, start, monkeypatch):
    """Such as with Ctrl-C. The program goes on just long enough to try to undo it."""
    with practice_shop(tmp_path) as api:
        started = start(api.address)

        def stopped(*_, **__):
            raise KeyboardInterrupt

        monkeypatch.setattr(started.changes, "_act", stopped)
        with pytest.raises(KeyboardInterrupt):
            change_region(started)
        monkeypatch.undo()
        assert not started.changes.undo_all()
        assert states(started) == ["unknown"]


# --- Manual changes


def manual_shop(folder):
    text = FAULT.read_text().replace(
        '"setting.region" =', '"setting.orders_write" = [true, false]\n"setting.region" ='
    )
    return practice_shop(folder, fault=text)


def manual_case():
    pair = setups()
    for setup, value in zip(pair, (True, False), strict=True):
        setup["settings"]["orders_write"] = value

    def change(text):
        return text.replace("/permissions/write", "/settings/orders_write")

    return {"working": pair[0], "failing": pair[1], "change": change}


@pytest.mark.parametrize("does_it", [True, False])
def test_the_user_makes_and_undoes_a_manual_change(tmp_path, start, does_it):
    path = "/settings/orders_write"
    with manual_shop(tmp_path) as api:
        started = start(api.address, **manual_case())
        test = started.approve_test(f"check {path}")
        assert "You will be asked to change" in started.shown[-1]
        answers = iter([True, False] if does_it else [False])

        def user(question):
            started.shown.append(question)
            if does_it:
                api.change_setting("cust-1002", "orders_write", next(answers))
            return does_it

        started.changes._ask = user
        started.changes.hold("failing", [path])
        assert started.changes.make(test, "failing", path) == does_it
        assert "Give the permission write" in started.shown[-1]
        assert started.changes.undo_all()
        assert ("Remove the permission" in started.shown[-1]) == does_it
    (change,) = started.database.select("changes")
    assert (change["made_by"], change["state"]) == ("user", "restored")


def test_the_user_is_not_asked_to_change_anything_before_the_test_is_approved(tmp_path, start):
    path = "/settings/orders_write"
    with manual_shop(tmp_path) as api:
        started = start(api.address, **manual_case())
        questions = len(started.shown)
        started.changes.hold("failing", [path])
        with pytest.raises(Refused):
            started.changes.make(started.new_test(), "failing", path)
        test = started.approve_test("tested")  # approved, but without this change
        with pytest.raises(Refused):
            started.changes.make(test, "failing", path)
        assert len(started.shown) == questions + 1 and api.requests() == []


def test_a_manual_change_that_is_not_undone_blocks_the_target(tmp_path, start):
    path = "/settings/orders_write"
    with manual_shop(tmp_path) as api:
        started = start(api.address, **manual_case())
        test = started.approve_test(f"check {path}")

        def user(question):
            if "Give the permission" in question:
                api.change_setting("cust-1002", "orders_write", True)
            return True

        started.changes._ask = user
        started.changes.hold("failing", [path])
        assert started.changes.make(test, "failing", path)
        assert not started.changes.undo_all()
    assert states(started) == ["not_restored"]


# --- Items that the tested request creates


def test_a_created_item_is_removed_before_the_next_request(tmp_path, start):
    with allowed_to_create(tmp_path) as api:
        started = start(api.address, **creating())
        test = started.approve_test(*CREATING)
        assert "12 random letters" in started.shown[-1]
        for _ in range(2):
            sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
            assert sent.status == 201
        methods = [request["method"] for request in api.requests()]
        assert methods == ["POST", "GET", "DELETE", "GET"] * 2
        markers = {json.loads(r["body"])["marker"] for r in api.requests() if r["method"] == "POST"}
        assert len(markers) == 2 and all(len(marker) == 22 for marker in markers)
    assert states(started) == ["restored", "restored"]
    assert started.limits.held_for_undo() == (0, 0)


def test_a_refused_request_is_searched_for_an_item_too(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = start(api.address, **creating())
        test = started.approve_test(*CREATING)
        sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
        assert sent.status == 403
        methods = [request["method"] for request in api.requests()]
        assert methods[0] == "POST" and set(methods[1:]) == {"GET"}
    assert states(started) == ["restored"]


@pytest.mark.covers("SE-42", "Rule 4")
@pytest.mark.parametrize("writes", [[("late", LATE)], [("normal", 0), ("late", LATE)]])
def test_a_late_item_or_a_late_cleanup_keeps_the_target_blocked(tmp_path, start, writes):
    options = creating(settling="", timeout=SHORT)
    with allowed_to_create(tmp_path, *writes) as api:
        started = start(api.address, timeout=SHORT, **options)
        test = started.approve_test(*CREATING)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test") is None
        assert states(started) == ["unknown"]
        time.sleep(LATE)
        assert states(started) == ["unknown"]
        with pytest.raises(Blocked):
            started.changes.send_tested(Planned("failing"), test, purpose="test")
        with pytest.raises(Blocked):
            start(api.address, **options)


@pytest.mark.parametrize("role", ["working", "failing"])
def test_a_request_that_creates_an_item_must_contain_the_marker(start, role):
    options = creating()
    options[role]["request"]["body"].pop("marker")
    with pytest.raises(CaseError, match="{marker}"):
        start("http://127.0.0.1:9", **options)


def test_an_item_that_was_made_but_is_not_found_blocks_the_target(start):
    """The search may be wrong, so an empty reply does not show that nothing is left."""
    answers = (reply(b"{}", "201 Created"), reply(b'{"orders": []}'))
    with SmallServer(*answers) as server:
        started = start(server.address, **creating())
        test = started.approve_test(*CREATING)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test") is None
    assert states(started) == ["not_restored"]


OURS = {"id": "ord-9", "type": "order", "customer": "cust-1002", "marker": "MARKER"}


@pytest.mark.covers("SE-09")
@pytest.mark.parametrize(
    "items",
    [
        [OURS | {"marker": "whodiffit-zzzzzzzzzzzz"}],
        [{name: value for name, value in OURS.items() if name != "marker"}],
        [OURS | {"type": "invoice"}],
        [OURS | {"customer": "cust-1001"}],
        [OURS | {"customer": "[CUSTOMER_B_ID]"}],
        [OURS | {"id": "../../customers/cust-1002"}],
        [OURS | {"id": "ord-9?all=1"}],
        [OURS | {"id": ""}],
        [OURS | {"id": None}],
        [OURS | {"id": "cust-1002"}],
        [OURS, OURS],
        [OURS, OURS | {"marker": None}],
        {"0": OURS},
        None,
    ],
)
def test_the_id_of_an_item_that_is_not_surely_ours_is_not_used(start, items):
    server = SmallServer(reply(b"{}", "201 Created"))

    def found():
        marker = server.requests[0].split(b'"marker":"')[1][:22]
        yield reply(json.dumps({"orders": items}).encode().replace(b"MARKER", marker))

    server.replies.append(found)
    with server:
        started = start(server.address, **creating())
        test = started.approve_test(*CREATING)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test") is None
    assert not any(request.startswith(b"DELETE") for request in server.requests)
    assert states(started) == ["not_restored"]


def test_the_same_reply_with_our_item_is_used(start):
    """Without this, the test above could pass because no ID is ever used."""
    server = SmallServer(reply(b"{}", "201 Created"))

    def found():
        gone = any(request.startswith(b"DELETE") for request in server.requests)
        marker = server.requests[0].split(b'"marker":"')[1][:22]
        items = json.dumps({"orders": [] if gone else [OURS]}).encode()
        yield reply(
            b"{}" if server.requests[-1].startswith(b"DELETE") else items.replace(b"MARKER", marker)
        )

    server.replies.append(found)
    with server:
        started = start(server.address, **creating())
        test = started.approve_test(*CREATING)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test").status == 201
    assert any(b"DELETE /v1/customers/cust-1002/orders/ord-9 " in r for r in server.requests)


# --- When something fails just after a change


@contextmanager
def open_database_again(start):
    with open_database() as database:
        yield database, partial(start, database=database)


@pytest.mark.covers("SE-41")
@pytest.mark.parametrize("settling", [{}, {"longest_effect_seconds": 0}])
def test_a_secret_that_was_missed_stops_the_tests_and_the_change_is_undone(
    tmp_path, start, monkeypatch, settling
):
    with practice_shop(tmp_path) as api:
        started = start(api.address, change=with_change(**settling))
        hider = started.access.hider
        test = started.approve_region()
        started.changes.hold("failing", [REGION])
        real, sent = hider.hide_json, []

        def missed(raw, *path):
            """The first hiding step misses the secret in the reply to the change."""
            hidden = real(raw, *path)
            if isinstance(raw, dict) and "body_is_json" in raw:
                sent.append(raw)
                if len(sent) == 2:
                    text = hidden.text.replace("region", TOKENS["CUSTOMER_B_TOKEN"])
                    return type(hidden)(text)
            return hidden

        monkeypatch.setattr(hider, "hide_json", missed)
        assert not started.changes.make(test, "failing", REGION)
        assert started.changes.is_unsafe
        with pytest.raises(SecretFound):
            started.changes.make(test, "failing", REGION)
        assert started.changes.undo_all() == bool(settling)
        assert region_of(api) == ("us" if settling else "eu")
    assert states(started) == (["restored"] if settling else ["unknown"])
    assert TOKENS["CUSTOMER_B_TOKEN"] not in started.everything_saved()
    (apply,) = [row for row in started.rows() if row["purpose"] == "apply"]
    assert apply["response_json"] is None and "thrown away" in apply["error"].text


@pytest.mark.covers("SE-43", "Rule 5")
def test_the_target_is_blocked_when_nothing_can_be_saved_after_a_change(
    tmp_path, start, monkeypatch
):
    with practice_shop(tmp_path) as api:
        with open_database_again(start) as (database, begin):
            started = begin(api.address)
            update = database.update

            def full(table, *args, **values):
                if table != "cases" and any(r["method"] == "PUT" for r in api.requests()):
                    raise sqlite3.OperationalError("database or disk is full")
                return update(table, *args, **values)

            monkeypatch.setattr(database, "update", full)
            with pytest.raises(sqlite3.OperationalError):
                change_region(started)
            sent = len(api.requests())
            with pytest.raises(sqlite3.OperationalError):
                started.changes.undo_all()
            assert len(api.requests()) == sent  # nothing more is sent
        with open_database_again(start) as (database, begin):
            assert [change["state"] for change in database.select("changes")] == ["unknown"]
            with pytest.raises(Blocked):
                begin(api.address)

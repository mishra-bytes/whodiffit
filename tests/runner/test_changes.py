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
from whodiffit.redact import SecretFound, UnsafeValue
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


# --- The reserve is checked again at the moment of the change


@pytest.mark.covers("Rule 12")
@pytest.mark.parametrize("held", [None, "a request less", "a second less"])
def test_nothing_is_changed_if_its_undo_is_not_held_back(tmp_path, start, held):
    with practice_shop(tmp_path) as api:
        started = start(api.address)
        test = started.approve_region()
        if held:
            (definition,) = [c for c in started.case.rules.changes if c.kind == "server"]
            requests, seconds = reserve_for(definition)
            is_request = held == "a request less"
            started.limits.hold_for_undo(requests - is_request, seconds - (not is_request))
        with pytest.raises(LimitReached, match="not held back"):
            started.changes.make(test, "failing", REGION)
        assert not any(request["method"] == "PUT" for request in api.requests())
    assert states(started) == ["restored"]


@pytest.mark.covers("Rule 12")
def test_the_user_is_not_asked_to_change_anything_without_a_reserve(tmp_path, start):
    path = "/settings/orders_write"
    with manual_shop(tmp_path) as api:
        started = start(api.address, **manual_case())
        test = started.approve_test(f"check {path}")
        questions = len(started.shown)
        with pytest.raises(LimitReached, match="not held back"):
            started.changes.make(test, "failing", path)
        assert len(started.shown) == questions
    assert states(started) == ["restored"]


@pytest.mark.covers("Rule 12")
def test_the_reserve_must_cover_every_open_change(tmp_path, start, monkeypatch):
    """The setting is changed and its undo is held back. The item needs its own reserve."""
    options = creating()
    create = options.pop("change")
    # Undoing the setting needs more than removing the item, so the largest one is not enough.
    more_checks = with_change(most_checks=9)
    with allowed_to_create(tmp_path) as api:
        started = start(api.address, change=lambda text: more_checks(create(text)), **options)
        steps = [f"{step} {REGION}" for step in ("check", "apply", "undo")]
        test = started.approve_test(*CREATING, *steps)
        started.changes.hold("failing", [REGION])
        assert started.changes.make(test, "failing", REGION)
        hold = started.limits.hold_for_undo
        monkeypatch.setattr(started.limits, "hold_for_undo", lambda requests, seconds: None)
        with pytest.raises(LimitReached, match="not held back"):
            started.changes.send_tested(Planned("failing"), test, purpose="test")
        assert not any(request["method"] == "POST" for request in api.requests())
        monkeypatch.setattr(started.limits, "hold_for_undo", hold)
        sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
        assert sent.reply.status == 201
        assert started.changes.undo_all()
        assert region_of(api) == "us"
    assert states(started) == ["restored"] * 3


@pytest.mark.covers("Rule 12")
def test_waiting_for_a_change_does_not_use_the_time_held_for_undoing(tmp_path, start):
    def short(text):
        text = with_change(wait_seconds=20, timeout_seconds=1)(text)
        return text.replace("[targets.working]", "[limits]\nminutes = 1.6\n\n[targets.working]", 1)

    waits = []
    with practice_shop(tmp_path) as api:
        started = start(api.address, change=short, sleep=waits.append)
        with pytest.raises(LimitReached, match="time limit"):  # 87 of 96 seconds are held back
            change_region(started)
        assert waits == [] and region_of(api) == "eu"
        assert started.changes.undo_all()
        assert region_of(api) == "us"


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
            return does_it or "sure that nothing was changed" in question

        started.changes._ask = user
        started.changes.hold("failing", [path])
        assert started.changes.make(test, "failing", path) == does_it
        assert "Give the permission write" in started.shown[-1 if does_it else -2]
        assert started.changes.undo_all()
        assert ("Remove the permission" in started.shown[-1]) == does_it
    (change,) = started.database.select("changes")
    assert (change["made_by"], change["state"]) == ("user", "restored")


def test_a_short_id_in_a_list_is_hidden_in_the_undo_record(start, monkeypatch):
    """The value is an item of the list, so the field of the list shows what it is."""
    path = "/settings/members/zq1w"
    working, failing = setups()
    working["settings"]["members"], failing["settings"]["members"] = [], ["zq1w"]

    def change(text):
        text = text.replace("unordered = [", 'unordered = ["/settings/members", ')
        text = 'customer_id_fields = ["members"]\n' + text.replace("cust-1002", "zq1w")
        return text.replace("/permissions/write", path)

    started = start("http://127.0.0.1:8000", working=working, failing=failing, change=change)
    monkeypatch.setattr(started.changes, "_look", lambda *_: "original")
    started.changes._ask = lambda question: "sure that nothing was changed" in question
    test = started.approve_test(f"check {path}")
    started.changes.hold("failing", [path])
    assert not started.changes.make(test, "failing", path)
    (saved,) = started.database.select("changes")
    assert saved["original_value"].text == '"[CUSTOMER_B_ID]"'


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


@pytest.mark.covers("Rule 12")
@pytest.mark.parametrize("waits_for", ["a manual undo", "what became of a cleanup"])
def test_the_rest_is_undone_before_the_user_is_asked(tmp_path, start, computer_sleeps, waits_for):
    """A person can take longer than the time held back, and that time is for undoing."""
    seen, path = [], "/settings/orders_write"
    is_manual = waits_for == "a manual undo"

    def user(question):
        if "Give the permission" in question:
            api.change_setting("cust-1002", "orders_write", True)
        elif "Remove the permission" in question or "Admin page" in question:
            seen.append(region_of(api))
            computer_sleeps(3700)
        return True

    if is_manual:
        options, shop = manual_case(), manual_shop(tmp_path)
    else:
        options = creating(settling="", timeout=SHORT)
        shop = allowed_to_create(tmp_path, ("normal", 0), ("normal", 0), ("lost reply", LATE))
    with shop as api:
        started = start(api.address, ask_text=lambda question: str(user(question)), **options)
        steps = [f"{step} {REGION}" for step in ("check", "apply", "undo")]
        test = started.approve_test(*steps, *([f"check {path}"] if is_manual else CREATING))
        started.changes._ask = user
        started.changes.hold("failing", [REGION, *([path] if is_manual else [])])
        assert started.changes.make(test, "failing", REGION)
        if is_manual:
            assert started.changes.make(test, "failing", path)
        else:  # the setting is not changed any more, so this reading may not be used
            sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
            assert sent is None
        assert not started.changes.undo_all()
        assert seen[0] == region_of(api) == "us"
    # With a manual change in the set, nothing is unblocked before a last check of everything.
    assert states(started)[0] == ("not_restored" if is_manual else "restored")
    assert states(started)[1] != "restored"
    with pytest.raises(Blocked):
        started.send("failing")


def test_a_reading_is_not_used_if_the_change_was_undone_during_it(tmp_path, start):
    options = creating(settling="", timeout=SHORT)
    writes = [("normal", 0), ("normal", 0), ("lost reply", LATE)]
    with allowed_to_create(tmp_path, *writes) as api:
        started = start(api.address, ask_text=lambda question: "the audit log", **options)
        steps = [f"{step} {REGION}" for step in ("check", "apply", "undo")]
        test = started.approve_test(*CREATING, *steps)
        started.changes.hold("failing", [REGION])
        assert started.changes.make(test, "failing", REGION)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test") is None
        assert region_of(api) == "us"
        assert started.changes.undo_all()
    assert states(started) == ["restored", "restored"]


@pytest.mark.parametrize("limit", ["requests", "a little time", "no time"])
def test_a_manual_change_is_asked_back_if_a_limit_is_reached(tmp_path, start, limit):
    """The user made it, so the user must be asked to undo it, or it is marked as left behind."""
    path, asked = "/settings/orders_write", []
    moment = 0.0
    options = manual_case()
    if limit == "requests":  # one ordinary check, and what is held for undoing
        change = options["change"]
        options["change"] = lambda text: change(text).replace(
            "[targets.working]", f"[limits]\nrequests = {1 + 6}\n\n[targets.working]", 1
        )

    def user(question):
        nonlocal moment
        asked.append(question)
        if "Give the permission" in question:
            api.change_setting("cust-1002", "orders_write", True)
            moment = {"requests": 0, "a little time": 3592, "no time": 3700}[limit]
        else:
            api.change_setting("cust-1002", "orders_write", False)
        return True

    with manual_shop(tmp_path) as api:
        started = start(api.address, clock=lambda: moment, **options)
        test = started.approve_test(f"check {path}")
        started.changes._ask = user
        started.changes.hold("failing", [path])
        with pytest.raises(LimitReached):
            started.changes.make(test, "failing", path)
        assert started.changes.undo_all() == (limit != "no time")
    if limit == "no time":
        assert states(started) == ["not_restored"]
    else:
        assert states(started) == ["restored"] and "Remove the permission" in asked[-1]


def test_two_manual_changes_are_undone_in_the_opposite_order(tmp_path, start):
    """The second can depend on the first. Both need the user, so neither has to go first."""
    asked, (first, second) = [], ("/settings/orders_write", "/settings/exports")
    text = FAULT.read_text().replace(
        '"setting.region" =',
        '"setting.orders_write" = [true, false]\n"setting.exports" = [true, false]\n'
        '"setting.region" =',
    )
    options = manual_case()
    for setup, on in (("working", True), ("failing", False)):
        options[setup]["settings"]["exports"] = on
    change = options["change"]

    def with_second(text):
        text = change(text)
        begin = text.index('kind = "manual"') - len("[[changes]]\n")
        end = text.find("[[changes]]", begin + 1)
        part = text[begin:] if end == -1 else text[begin:end]
        return text + "\n" + part.replace("orders_write", "exports").replace("ermission", "witch")

    def user(question):
        asked.append((name := second if "witch" in question else first, "Remove" in question))
        api.change_setting("cust-1002", name.rpartition("/")[2], not asked[-1][1])
        return True

    with practice_shop(tmp_path, fault=text) as api:
        started = start(api.address, **options | {"change": with_second})
        test = started.approve_test(f"check {first}", f"check {second}")
        started.changes._ask = user
        started.changes.hold("failing", [first, second])
        assert all(started.changes.make(test, "failing", path) for path in (first, second))
        assert started.changes.undo_all()
    assert asked == [(first, False), (second, False), (second, True), (first, True)]


def test_an_item_is_settled_once_if_a_manual_change_is_undone_first(tmp_path, start):
    """Undoing the manual change asks the user too, and must not start on the item again."""
    path, asked = "/settings/orders_write", []
    options, manual = creating(settling="", timeout=SHORT), manual_case()
    for setup in ("working", "failing"):
        options[setup]["settings"] = manual[setup]["settings"]
    change = options["change"]
    text = FAULT.read_text().replace(
        '"setting.region" =', '"setting.orders_write" = [true, false]\n"setting.region" ='
    )
    text = text.replace('orders_read" = [true, false]', 'orders_read" = [true, true]')

    def user(question):
        asked.append(question)
        if "permission write" in question:
            api.change_setting("cust-1002", "orders_write", "Give" in question)
        return True

    with practice_shop(tmp_path, ("lost reply", LATE), fault=text) as api:
        started = start(
            api.address,
            timeout=SHORT,
            ask_text=lambda question: str(user(question)),
            **options | {"change": lambda text: manual["change"](change(text))},
        )
        test = started.approve_test(*CREATING, f"check {path}")
        started.changes._ask = user
        started.changes.hold("failing", [path])
        assert started.changes.make(test, "failing", path)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test") is None
        assert started.changes.undo_all()
    assert states(started) == ["restored", "restored"]
    assert sum("Nobody knows" in question for question in asked) == 1


# --- Items that the tested request creates


def test_a_created_item_is_removed_before_the_next_request(tmp_path, start):
    with allowed_to_create(tmp_path) as api:
        started = start(api.address, **creating())
        test = started.approve_test(*CREATING)
        assert "12 random letters" in started.shown[-1]
        for _ in range(2):
            sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
            assert sent.reply.status == 201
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
        assert sent.reply.status == 403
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


def test_a_cleanup_that_is_not_confirmed_is_not_sent_again(tmp_path, start):
    with allowed_to_create(tmp_path, ("normal", 0), ("slow", 60)) as api:
        started = start(api.address, **creating())
        test = started.approve_test(*CREATING)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test") is None
        assert states(started) == ["not_restored"]
        assert not started.changes.undo_all()
        assert [r["method"] for r in api.requests()].count("DELETE") == 1
    assert states(started) == ["not_restored"]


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
        sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
        assert sent.reply.status == 201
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


@pytest.mark.covers("SE-41")
def test_a_change_is_undone_when_no_reply_can_be_hidden(tmp_path, start, monkeypatch):
    """The program cannot see that the undo worked, so the target stays blocked."""
    with practice_shop(tmp_path) as api:
        started = start(api.address, change=with_change(longest_effect_seconds=0))
        change_region(started)
        assert region_of(api) == "eu"
        hider = started.access.hider
        real = hider.hide_json

        def cannot(raw, *path):
            if isinstance(raw, dict) and "body_is_json" in raw:
                raise UnsafeValue("made up")
            return real(raw, *path)

        monkeypatch.setattr(hider, "hide_json", cannot)
        assert not started.changes.undo_all()
        assert region_of(api) == "us"
    assert states(started) == ["not_restored"]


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

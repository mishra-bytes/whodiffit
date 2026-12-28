"""The block on a target that is still changed, and `whodiffit restore`."""

import inspect
import json
import time

import httpx2
import pytest
from made_up_case import setups
from practice_shop import (
    CREATING,
    LATE,
    SHORT,
    allowed_to_create,
    change_region,
    creating,
    practice_shop,
    states,
)
from started_case import REGION, TOKENS, StartedCase, with_change

from whodiffit.case import CaseError, load_case
from whodiffit.db import open_database
from whodiffit.runner.changes import check_restored, leftovers
from whodiffit.runner.guard import Blocked, Declined, Planned, Refused, fingerprint, is_same_target

# --- Recognising a target

KEY = b"k" * 32


def target(customer="cust-1001", address="https://api.shop.test", ignores=False):
    return fingerprint(KEY, {"address": address, "customer": customer, "ignores_capitals": ignores})


@pytest.mark.covers("CF-04", "CF-05")
@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        (target(), target(), True),
        (target(), target("cust-1002"), False),
        (target(), target(address="https://other.shop.test"), False),
        (target(), target(address="https://api.shop.test:8443"), True),  # the same machine
        (target(), target("cust%2D1001"), True),
        (target("abc"), target("ABC"), False),
        (target("abc", ignores=True), target("ABC"), True),
        (target("abc"), target("ABC", ignores=True), True),
        (target("abc", ignores=True), target("abd", ignores=True), False),
        (target(None), target(), True),  # the credential alone does not say who it is
        (target(), target(None), True),
        (target(None), target(None, "https://other.shop.test"), False),
    ],
)
def test_when_two_targets_are_the_same(first, second, same):
    assert is_same_target(first, second) == same
    assert is_same_target(second, first) == same


def test_a_fingerprint_does_not_show_the_customer_and_needs_the_key():
    assert "1001" not in json.dumps(target())
    other = fingerprint(
        b"x" * 32,
        {"address": "https://api.shop.test", "customer": "cust-1001", "ignores_capitals": False},
    )
    assert other["as_written"] != target()["as_written"]


def leave_blocked(start, api) -> StartedCase:
    started = start(api.address)
    change_region(started)
    return started


@pytest.mark.covers("Rule 5", "SE-45")
def test_a_block_holds_when_the_setups_are_the_other_way_round(tmp_path, start):
    def swapped(text):
        for one, two in (("cust-1001", "cust-1002"), ("CUSTOMER_A_TOKEN", "CUSTOMER_B_TOKEN")):
            text = text.replace(one, "X").replace(two, one).replace("X", two)
        return text

    with practice_shop(tmp_path) as api:
        leave_blocked(start, api)
        with pytest.raises(Blocked):
            start(api.address, change=swapped)


@pytest.mark.covers("SE-46")
def test_another_customer_with_the_same_name_in_its_case_is_not_blocked(tmp_path, start):
    def others(text):
        return text.replace("cust-1001", "cust-2001").replace("cust-1002", "cust-2002")

    with practice_shop(tmp_path) as api:
        first = leave_blocked(start, api)
        second = start(api.address, change=others)
        for started in (first, second):  # both call it by the same name
            assert "[CUSTOMER_B_ID]" in started.shown[2]


@pytest.mark.covers("SE-47")
def test_a_case_that_names_no_customer_is_blocked_by_every_change_on_its_host(tmp_path, start):
    def unnamed(text):
        return text.replace(
            'customer = "cust-1001"\nignores_capitals = false', "credential_only = true"
        )

    pair = setups()
    pair[0]["request"]["path"] = "/v1/orders"
    with practice_shop(tmp_path) as api:
        start(api.address, change=unnamed, working=pair[0])
        leave_blocked(start, api)
        with pytest.raises(Blocked):
            start(api.address, change=unnamed, working=pair[0])


@pytest.mark.covers("CF-05")
@pytest.mark.parametrize("who_ignores", ["the blocked case", "the new case", "neither"])
def test_other_capitals_do_not_get_around_a_block(tmp_path, start, who_ignores):
    def ignoring(text):
        return text.replace("ignores_capitals = false", "ignores_capitals = true")

    def capitals(text):
        return text.replace("cust-1002", "CUST-1002")

    with practice_shop(tmp_path) as api:
        started = start(
            api.address, change=ignoring if who_ignores == "the blocked case" else lambda text: text
        )
        change_region(started)
        new = (lambda text: ignoring(capitals(text))) if who_ignores == "the new case" else capitals
        if who_ignores == "neither":
            start(api.address, change=new)
        else:
            with pytest.raises(Blocked):
                start(api.address, change=new)


@pytest.mark.covers("CF-04")
def test_a_customer_with_letters_needs_the_rule_about_capitals(tmp_path, start):
    with pytest.raises(CaseError, match="ignores_capitals"):
        start("http://127.0.0.1:9", change=lambda t: t.replace("ignores_capitals = false\n", ""))


@pytest.mark.covers("SE-44")
def test_no_case_can_choose_another_database(tmp_path, start, monkeypatch):
    with practice_shop(tmp_path) as api:
        leave_blocked(start, api)
        for name in ("WHODIFFIT_DB", "WHODIFFIT_HOME", "WHODIFFIT_DATABASE"):
            monkeypatch.setenv(name, str(tmp_path / "other.db"))
        with pytest.raises(Blocked):
            start(api.address)
        for line in ('database = "other.db"', 'home = "."'):
            with pytest.raises(CaseError):
                start(api.address, change=lambda text, line=line: f"{line}\n{text}")
    assert list(inspect.signature(open_database).parameters) == ["confirm_new_start"]


# --- `whodiffit restore`


def restore(started, answers=(), texts=(), environment=TOKENS, folder=None, **options):
    shown, texts = [], iter(texts)
    answers = iter(answers)

    def ask(question):
        shown.append(question)
        return next(answers, True)

    def ask_text(question):
        shown.append(question)
        return next(texts, "")

    case = load_case(folder or started.case.folder)
    results = check_restored(case, 1, started.database, environment, ask, ask_text, **options)
    return list(results.values()), shown


def test_restore_unblocks_only_what_a_check_shows_as_undone(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = leave_blocked(start, api)
        sent = len(api.requests())
        results, shown = restore(started)
        assert results == [False]
        assert states(started) == ["applied"]
        assert "check /settings/region" in shown[1] and "apply" not in shown[1]
        api.change_setting("cust-1002", "region", "us")
        assert restore(started)[0] == [True]
        assert states(started) == ["restored"]
        assert {r["method"] for r in api.requests()[sent:]} == {"GET"}
        assert len(api.requests()) == sent + 2
        start(api.address)
    rows = [row for row in started.rows() if row["limit_used"] == "restore"]
    assert len(rows) == 2
    kinds = [row["kind"] for row in started.database.select("approvals", case_id=1)]
    assert kinds.count("restore") == 2


@pytest.mark.covers("SE-42", "Rule 5")
def test_restore_does_not_believe_a_normal_value_after_an_unknown_outcome(tmp_path, start):
    with practice_shop(tmp_path, ("never", LATE)) as api:
        started = start(api.address, change=with_change(timeout_seconds=SHORT))
        assert not change_region(started)
        sent = len(api.requests())
        results, shown = restore(started)  # the user has nothing to show
        assert results == [False] and len(api.requests()) == sent
        assert "does not prove" in shown[-1]
        assert restore(started, answers=[True, True, False], texts=["audit log", "op-1"])[0] == [
            False
        ]
        assert states(started) == ["unknown"]
        results, _ = restore(started, texts=["the audit log of the shop", "op-77"])
        assert results == [True]
    (change,) = started.database.select("changes")
    settled = json.loads(change["settled_by"].text)
    assert settled["operation"] == "op-77" and settled["source"] == "the audit log of the shop"
    assert settled["setting"] == REGION and settled["change"] == 1
    assert settled["sent_at"].startswith("20") and len(settled["target"]) == 64


def test_restore_accepts_the_documented_longest_time(tmp_path, start):
    settling = with_change(timeout_seconds=SHORT, longest_effect_seconds=60)
    with practice_shop(tmp_path, ("lost reply", LATE)) as api:
        started = start(api.address, change=settling)
        assert not change_region(started)
        api.change_setting("cust-1002", "region", "us")
        assert restore(started)[0] == [False]  # too early, and the user has nothing to show
        assert restore(started, now=lambda: time.time() + 120)[0] == [True]


def test_restore_needs_the_same_case_folder(tmp_path, start):
    with practice_shop(tmp_path) as api:
        started = leave_blocked(start, api)
        file = started.case.folder / "case.toml"
        text = file.read_text()
        for old, new in (("cust-1002", "cust-1003"), ("settings/region", "settings/regions")):
            file.write_text(text.replace(old, new))
            with pytest.raises((CaseError, Refused)):
                restore(started)
        assert states(started) == ["applied"]


def test_restore_checks_a_created_item(tmp_path, start):
    options = creating(settling="", timeout=SHORT)
    with allowed_to_create(tmp_path, ("lost reply", LATE)) as api:
        started = start(api.address, timeout=SHORT, **options)
        test = started.approve_test(*CREATING)
        assert started.changes.send_tested(Planned("failing"), test, purpose="test") is None
        assert restore(started, texts=["audit log", ""])[0] == [False]  # it is still there
        headers = {"authorization": "Bearer made-up-token-for-1002"}
        httpx2.delete(f"{api.address}/v1/customers/cust-1002/orders/ord-2", headers=headers)
        assert restore(started)[0] == [True]
    assert leftovers(started.database, 1) == []


@pytest.mark.covers("SE-42")
def test_an_old_settlement_does_not_settle_a_later_undo(tmp_path, start):
    settling = with_change(timeout_seconds=SHORT, finished_when_seen=True)
    with practice_shop(tmp_path, ("lost reply", LATE), ("never", LATE)) as api:
        started = start(api.address, change=settling)
        assert not change_region(started)
        assert not started.changes.undo_all()  # the change was settled, and the undo was not
        assert states(started) == ["unknown"]
        api.change_setting("cust-1002", "region", "us")
        assert restore(started)[0] == [False]
        assert restore(started, texts=["the audit log", "op-2"])[0] == [True]


@pytest.mark.parametrize("answers", [[False], [True, False]])
def test_a_no_in_restore_keeps_the_approvals_of_the_case(tmp_path, start, answers):
    with practice_shop(tmp_path) as api:
        started = leave_blocked(start, api)
        before = started.database.select("approvals", decision="yes")
        assert all(row["scope_json"] for row in before)
        sent = len(api.requests())
        with pytest.raises(Declined):
            restore(started, answers=answers)
        after = {row["id"]: row for row in started.database.select("approvals")}
        assert all(after[row["id"]] == row for row in before)
        assert len(api.requests()) == sent

"""The block on a target that is still changed, and `whodiffit restore`."""

import inspect
import json
import re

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
from small_server import make_certificate
from started_case import REGION, TOKENS, StartedCase, with_change

from whodiffit.case import CaseError, load_case
from whodiffit.db import open_database
from whodiffit.limits import elapsed
from whodiffit.runner.changes import Change, check_restored, definition_of, leftovers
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


def leave_blocked(start, api, **options) -> StartedCase:
    started = start(api.address, **options)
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
    # One asks a question and one shows a message. Neither can name a file.
    assert list(inspect.signature(open_database).parameters) == [
        "confirm_new_start",
        "tell_of_upgrade",
    ]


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
        assert restore(started, clock=lambda: elapsed() + 120)[0] == [True]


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


OTHER_PLANS = {
    "settles at once": ("most_checks = 2\n", "most_checks = 2\nlongest_effect_seconds = 0\n"),
    "settles when seen": ("most_checks = 2\n", "most_checks = 2\nfinished_when_seen = true\n"),
    "another audit log": ("Admin page, Audit log", "My own notes"),
    "another place": ('value_at = "/value"', 'value_at = "/name"'),
    "missing looks normal": ("wait_seconds = 0\n", "wait_seconds = 0\nmissing_status = 200\n"),
    "another check": ("settings/region", "settings/currency"),
    "another waiting time": ("wait_seconds = 0", "wait_seconds = 1"),
    "another timeout": ("timeout_seconds = 5", "timeout_seconds = 6"),
    "another customer": ("cust-1002", "cust-1003"),
    "the other customer": ("cust-1001", "cust-9999"),
    "capitals": ("ignores_capitals = false", "ignores_capitals = true"),
    "another address": ("http://127.0.0.1", "http://localhost"),
    "another network": ('network = ["127.0.0.1"]', 'network = ["127.0.0.1", "127.0.0.2"]'),
    "another credential": ("CUSTOMER_B_TOKEN", "CUSTOMER_C_TOKEN"),
    "another sign-in": (
        'name = "CUSTOMER_B_TOKEN"',
        'name = "CUSTOMER_B_TOKEN", field = "x-key", format = "{credential}"',
    ),
    "less is hidden": ("unordered =", 'customer_id_fields = ["shop"]\nunordered ='),
}


@pytest.mark.parametrize("change", OTHER_PLANS.values(), ids=OTHER_PLANS)
def test_the_folder_cannot_replace_the_approved_undo_plan(tmp_path, start, change):
    with practice_shop(tmp_path) as api:
        started = leave_blocked(start, api)
        file = started.case.folder / "case.toml"
        assert change[0] in file.read_text()
        file.write_text(file.read_text().replace(*change))
        refuse_the_folder(started, api)


@pytest.mark.parametrize("place", ["working.json", "failing.json"])
def test_the_folder_cannot_bring_another_original_value(tmp_path, start, place):
    with practice_shop(tmp_path) as api:
        started = leave_blocked(start, api)
        file = started.case.folder / place
        file.write_text(re.sub('"region": "[a-z]+"', '"region": "asia"', file.read_text()))
        refuse_the_folder(started, api)


def test_the_folder_cannot_hide_less_than_before(tmp_path, start):
    """A reply to a check could repeat such a value under a name that says nothing."""
    pair = setups()
    for setup in pair:
        setup["settings"]["signing_secret"] = "made-up-signing-value-42"
    with practice_shop(tmp_path) as api:
        started = leave_blocked(start, api, working=pair[0], failing=pair[1])
        for place in ("working.json", "failing.json"):
            file = started.case.folder / place
            content = json.loads(file.read_text())
            del content["settings"]["signing_secret"]
            file.write_text(json.dumps(content))
        refuse_the_folder(started, api)


def refuse_the_folder(started, api):
    """Before any question, any request, and any change of what is saved."""
    before, sent, questions = started.everything_saved(), len(api.requests()), []

    def ask(question):
        questions.append(question)
        return True

    case = load_case(started.case.folder)
    with pytest.raises(CaseError, match="the undo plan that you approved"):
        check_restored(case, 1, started.database, TOKENS, ask, lambda _: "the audit log")
    assert questions == [] and len(api.requests()) == sent
    assert started.everything_saved() == before


def test_a_folder_with_the_same_undo_plan_is_accepted(tmp_path, start):
    """What does not matter for undoing may be different, such as the name or another limit."""
    with practice_shop(tmp_path) as api:
        started = leave_blocked(start, api)
        api.change_setting("cust-1002", "region", "us")
        file = started.case.folder / "case.toml"
        text = file.read_text().replace("Orders are refused", "Orders fail")
        file.write_text(text.replace("[pass]", "[limits]\nrequests = 9\n\n[pass]", 1))
        assert restore(started)[0] == [True]


def test_another_certificate_in_the_folder_is_refused(tmp_path, start):
    folder = tmp_path / "case"
    folder.mkdir()
    certificates = [make_certificate(tmp_path, "shop.test", name) for name in ("one", "two")]
    (folder / "server.pem").write_bytes(certificates[0].read_bytes())

    def private(text):
        return (
            text.replace("127.0.0.1:9", "shop.test")
            .replace("http:", "https:")
            .replace(
                'network = ["127.0.0.1"]', 'network = ["127.0.0.1"]\ncertificate = "server.pem"'
            )
        )

    started = start("http://127.0.0.1:9", change=private)
    test = started.approve_region()
    change = Change(0, test, "failing", REGION, definition_of(started.case, "failing", REGION))
    started.changes._record(change)
    started.changes._save(change, "applied")
    (folder / "server.pem").write_bytes(certificates[1].read_bytes())
    with pytest.raises(CaseError, match="the undo plan that you approved"):
        restore(started)


def test_restore_names_the_time_of_the_change_and_not_of_a_later_check(tmp_path, start):
    with practice_shop(tmp_path, ("never", LATE)) as api:
        started = start(api.address, change=with_change(timeout_seconds=SHORT))
        assert not change_region(started)
        assert not started.changes.undo_all()  # this only looks at the value, a little later
        assert started.rows()[-1]["purpose"] == "confirm_restored"
        (apply,) = [row for row in started.rows() if row["purpose"] == "apply"]
        started.database.update("requests", apply["id"], sent_at=1_700_000_000.0)
        _, shown = restore(started)
    assert "at 2023-11-14T22:13:20+00:00" in shown[-1]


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

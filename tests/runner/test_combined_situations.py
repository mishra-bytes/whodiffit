"""Several rules at once. The expected results were written from the documents, without the code."""

import json
import re
from collections import Counter

import pytest
from made_up_case import setups
from practice_shop import CREATED_ITEM, states
from small_server import SmallServer, reply
from started_case import TOKENS, StartedCase
from stop_by_force import stop_by_force
from table_api import TableApi, with_headers

from whodiffit.case import CaseError, load_case
from whodiffit.db import open_database
from whodiffit.runner.changes import check_restored, leftovers, reserve_for, reserve_for_all
from whodiffit.runner.guard import Blocked, Refused
from whodiffit.runner.proof import work_out
from whodiffit.runner.runner import CaseStopped

NOWHERE = "http://127.0.0.1:9"
P, F, U, R = "pass", "target failure", "unclear", "limited"
STATUS = (
    'status_check = { request = { method = "GET", path = "/v1/operations/{operation}" }, '
    'state_at = "/state", ended = ["done"] }\n'
)
AUDIT = 'audit_log = "Admin page"\n'
# Waiting time, request timeout, and what settles a lost reply
TIMES = {
    "a": (1, 2, "longest_effect_seconds = 12\n" + AUDIT),
    "b": (2, 3, "longest_effect_seconds = 12\n" + AUDIT + STATUS),
    "c": (3, 4, "longest_effect_seconds = 12\n" + AUDIT),
}
MANUAL = """what_to_do = "Give the permission {name}."
how_to_undo = "Remove the permission {name}."
"""


def answer(status: int, body: dict, headers: str = "") -> bytes:
    return reply(json.dumps(body).encode(), f"{status} Made up", headers)


PASSED, FAILED = answer(200, {"orders": []}), answer(403, {"code": "permission_missing"})


def limited(seconds: int) -> bytes:
    return answer(429, {"code": "slow_down"}, f"Retry-After: {seconds}\r\n")


class SettingsApi(SmallServer):
    """Keeps numbers as settings of the two customers. All must be 1 for a pass."""

    def __init__(self, names: str):
        self.values = {"cust-1001": dict.fromkeys(names, 1), "cust-1002": dict.fromkeys(names, 0)}
        self.sent: list[str] = []  # such as `tested`, `check a` or `write a`
        self.tested = lambda values: PASSED if all(values.values()) else FAILED
        self.write = lambda values, name, value: values.__setitem__(name, value)
        super().__init__(self.respond)

    def respond(self):
        head, _, body = self.requests[-1].partition(b"\r\n\r\n")
        method, path, _ = head.split(b"\r\n")[0].decode().split(" ")
        customer, _, name = path.removeprefix("/v1/customers/").partition("/")
        name = name.removeprefix("settings/")
        if path.startswith("/v1/operations/"):
            self.sent.append("status")
            yield answer(200, {"state": "done"})
        elif name == "orders":
            self.sent.append("tested")
            yield self.tested(self.values[customer])
        elif method == "PUT":
            self.sent.append(f"write {name}")
            self.write(self.values[customer], name, json.loads(body)["value"])
            yield answer(200, {})
        else:
            self.sent.append(f"check {name}")
            yield answer(200, {"value": self.values[customer][name]})


def settings_case(names: str, groups: tuple[str, ...] = (), times=TIMES, manual="") -> dict:
    """A case where only these settings differ. The user changes those named in `manual`."""
    pair = setups()
    for setup, value in zip(pair, (1, 0), strict=True):
        setup |= {"settings": dict.fromkeys(names, value), "permissions": []}
        setup["request"]["headers"] = {}
    changes = ""
    for name in names:
        wait, timeout, settling = times[name]
        path = f"/v1/customers/{{customer}}/settings/{name}"
        header = ', headers = { idempotency-key = "{operation}" }' if STATUS in settling else ""
        write = f'{{ method = "PUT", path = "{path}", body = {{ value = "{{value}}" }}{header} }}'
        way = f"apply = {write}\nundo = {write}\n"
        kind = "manual" if name in manual else "server"
        for role in ("working", "failing"):
            changes += (
                f'\n[[changes]]\nkind = "{kind}"\npath = "/settings/{name}"\nsetup = "{role}"\n'
                f'check = {{ method = "GET", path = "{path}" }}\nvalue_at = "/value"\n'
                f"{way if kind == 'server' else MANUAL.format(name=name)}{settling}"
                f"wait_seconds = {wait}\ntimeout_seconds = {timeout}\nmost_checks = 1\n"
            )
    listed = [[f"/settings/{name}" for name in group] for group in groups]

    def change(text: str) -> str:
        text = text.replace('unordered = ["/permissions"]\n', f"groups = {json.dumps(listed)}\n")
        text = text.replace('changes_every_run = ["/request/headers/x-sent-at"]\n', "")
        return text[: text.index("[[changes]]")] + changes

    return {"working": pair[0], "failing": pair[1], "change": change}


def only_cause(started) -> int:
    (unit,) = started.runner.units
    return started.runner.add_cause([unit], "search")


def test_groups_that_overlap_do_not_start_if_undoing_all_of_them_does_not_fit(start):
    moment = 0.0
    with SettingsApi("abc") as api:
        started = start(api.address, clock=lambda: moment, **settings_case("abc", ("ab", "bc")))
        moment = 3600 - 26.0  # undoing needs 27 seconds
        cause = only_cause(started)
        with pytest.raises(CaseStopped):
            started.runner.prove(cause)
        assert api.sent == [] and set(api.values["cust-1002"].values()) == {0}
    (row,) = started.database.select("causes")
    assert row["label"] == "Unconfirmed" and "not enough time" in row["label_reason"]
    assert started.database.select("changes") == []
    needs = [reserve_for(each) for each in started.case.rules.changes if each.setup == "failing"]
    assert sum(n for n, _ in needs) >= 7 and sum(seconds for _, seconds in needs) >= 27


def test_a_long_rate_limit_and_an_undo_that_does_nothing(start):
    """The wait would use the time for undoing. One undo is accepted, but changes nothing."""
    moment, waits = 0.0, []
    with SettingsApi("abc") as api:
        started = start(
            api.address,
            clock=lambda: moment,
            sleep=waits.append,
            **settings_case("abc", ("ab", "bc")),
        )

        def tested(values):
            nonlocal moment
            if not all(values.values()):
                return FAILED
            api.write = lambda values, name, value: (
                values.__setitem__(name, value) if name != "a" else None
            )
            moment = 3600 - started.limits.held_for_undo()[1] - 3
            return limited(15)

        api.tested = tested
        with pytest.raises(CaseStopped):
            started.runner.prove(only_cause(started))
        writes = [each for each in api.sent if each.startswith("write")]
        assert writes == ["write a", "write b", "write c", "write c", "write b", "write a"]
        assert api.sent.count("tested") == 4 and 15 not in waits
        assert api.values["cust-1002"] == {"a": 1, "b": 0, "c": 0}
    assert states(started) == ["not_restored", "restored", "restored"]
    (test,) = started.database.select("tests")
    assert (test["state"], test["valid"]) == ("unfinished", 0)
    assert started.database.select("causes")[0]["label"] == "Unconfirmed"
    with pytest.raises(Blocked):
        started.send("failing")


def test_the_audit_entry_of_another_operation_settles_nothing(tmp_path, database):
    """Yesterday's entry is for the same setting. The late change arrives after it is offered."""
    options = settings_case("a", times={"a": (1, 0.3, AUDIT)})
    asked, sleeps = [], []

    def restore(is_exact: bool):
        def ask(question):
            asked.append(question)
            return is_exact if "exactly this operation" in question else True

        return check_restored(
            started.case, 1, database, TOKENS, ask, lambda _: "the audit log", sleep=sleeps.append
        )

    with SettingsApi("a") as api:
        late = []

        def lost(values, name, value):
            late.append(value)
            raise OSError  # no reply, and no effect yet

        api.write = lost
        started = StartedCase(tmp_path / "case", database, api.address, **options)
        with pytest.raises(CaseStopped):
            started.runner.prove(only_cause(started))
        assert api.sent[-1] == "check a" and api.values["cust-1002"]["a"] == 0
        assert list(restore(is_exact=False).values()) == [False]
        assert states(started) == ["unknown"]
        with pytest.raises(Blocked):
            StartedCase(tmp_path / "case", database, api.address, **options)
        api.values["cust-1002"]["a"] = late[0]
        assert list(restore(is_exact=True).values()) == [False]  # it arrived, and is still there
        api.values["cust-1002"]["a"] = 0  # the user puts it back
        assert list(restore(is_exact=True).values()) == [True]
        assert api.sent.count("write a") == 1
        StartedCase(tmp_path / "case", database, api.address, **options)
    (cause,) = database.select("causes")
    assert cause["label"] == "Unconfirmed"


PROVE_A_GROUP = """
from pathlib import Path
from started_case import StartedCase
from test_combined_situations import only_cause, settings_case
from whodiffit.db import open_database
with open_database() as database:
    options = settings_case("ac", ("ac",))
    started = StartedCase(Path({folder!r}), database, {address!r}, sleep=lambda _: None, **options)
    started.runner.check_start()
    started.runner.prove(only_cause(started))
"""


@pytest.mark.covers("Rule 5")
def test_a_crash_after_a_request_was_counted_but_never_sent(tmp_path):
    folder = tmp_path / "case"
    with SettingsApi("ac") as api:
        program = f"import sys\nsys.path.insert(0, {str(__file__.rpartition('/')[0])!r})\n"
        program += PROVE_A_GROUP.format(folder=str(folder), address=api.address)
        # 16 starting readings, 3 unchanged ones, 3 requests for `a`, the look at `c`, its change
        stop_by_force(program, "whodiffit.runner.http:exchange", "before", 24)
        assert len(api.requests) == 23 and api.values["cust-1002"] == {"a": 1, "c": 0}
        api.values["cust-1002"]["a"] = 0
        with open_database() as database:
            assert database.used(1)[0] == 24
            assert [c["state"] for c in database.select("changes")] == ["applied", "unknown"]
            asked = []

            def restore():
                return check_restored(
                    load_case(folder),
                    1,
                    database,
                    TOKENS,
                    lambda question: asked.append(question) or True,
                    lambda _: "",
                    clock=lambda: database.select("changes")[1]["updated_clock"] + 60,
                )

            file = folder / "case.toml"
            original = file.read_text()
            file.write_text(re.sub(r'(undo = .*?settings/)c"', r'\1other"', original))
            assert file.read_text() != original
            with pytest.raises(CaseError):
                restore()
            assert asked == [] and len(api.requests) == 23
            file.write_text(original)
            assert list(restore().values()) == [True, True]
            assert Counter(api.sent[23:]) == {"check a": 1, "check c": 1}
            assert database.used(1)[0] == 24
            tests = database.select("tests")
            assert [(t["state"], t["valid"]) for t in tests[2:]] == [("unfinished", 0)]
            assert work_out(database, 1)[0] == "Unconfirmed"


class ItemsApi(SmallServer):
    """Creates an item for each accepted request. `tested` gives a reply, and says if it does."""

    def __init__(self, tested):
        self.items: dict[str, str] = {}
        self.sent: list[str] = []
        self.can_remove = lambda number: True
        self._tested, self._number = tested, 0
        super().__init__(self.respond)

    def respond(self):
        head, _, body = self.requests[-1].partition(b"\r\n\r\n")
        method, path, _ = head.split(b"\r\n")[0].decode().split(" ")
        self.sent.append(method)
        if method == "POST":
            self._number += 1
            answered, creates = self._tested(b"x-mode: new" in head.lower())
            if creates:
                self.items[json.loads(body)["marker"]] = f"J-{self._number}"
            yield answered
        elif method == "DELETE":
            number = path.rpartition("/")[2]
            if self.can_remove(number):
                self.items = {name: each for name, each in self.items.items() if each != number}
            yield answer(200, {})
        else:
            customer = path.split("/")[3]
            yield answer(
                200,
                {
                    "orders": [
                        {"id": number, "marker": name, "type": "order", "customer": customer}
                        for name, number in self.items.items()
                    ]
                },
            )


def creating_case(failure: str = "status = 403", code: str = "permission_missing") -> dict:
    pair = setups()
    for setup, mode in zip(pair, ("new", "old"), strict=True):
        setup |= {"settings": {}, "permissions": []}
        setup["request"] |= {"method": "POST", "body": {"marker": "{marker}"}}
        setup["request"]["headers"] = {"x-mode": mode}
    pair[0]["response"] = {"status": 201, "body": {"id": "J-0"}}
    pair[1]["response"] = {"status": int(failure[-3:]), "body": {"code": code}}
    item = CREATED_ITEM.replace("TIMEOUT", "2").replace("most_checks = 2", "most_checks = 1")
    item = item.replace("SETTLING", "finished_when_seen = true\nlongest_effect_seconds = 8")

    def change(text: str) -> str:
        text = text.replace('unordered = ["/permissions"]\n', "")
        text = text.replace('changes_every_run = ["/request/headers/x-sent-at"]\n', "")
        text = text.replace('changes = "nothing"', 'changes = "creates an item"')
        text = text.replace("[pass]", f"{item}\n[pass]", 1).replace("status = 403", failure)
        text = text.replace('"permission_missing"', f'"{code}"')
        text = text.replace('status = 200\nexists = ["/orders"]', 'status = 201\nexists = ["/id"]')
        text = text[: text.index("[[changes]]")]
        return text + '[[changes]]\nkind = "request"\npath = "/request/headers/x-mode"\n'

    return {"working": pair[0], "failing": pair[1], "change": change}


def test_a_limited_request_creates_an_item_and_the_next_item_stays(start):
    waits = []
    replies = iter([limited(2), answer(201, {"id": "J-5"})])

    def tested(is_new):
        return (next(replies), True) if is_new else (FAILED, False)

    with ItemsApi(tested) as api:
        api.can_remove = lambda number: number != "J-5"
        started = start(api.address, sleep=waits.append, **creating_case())
        with pytest.raises(CaseStopped):
            started.runner.prove(only_cause(started))
        # The item of the limited request is found, removed and gone. The next one is still there.
        assert "".join(each[0] for each in api.sent).endswith("PGGDGPGDG")
        assert api.sent.count("POST") == 5 and api.sent.count("DELETE") == 2
        assert list(api.items.values()) == ["J-5"]
    assert waits.count(2) == 1
    assert states(started) == ["restored"] * 4 + ["not_restored"]
    (test,) = started.database.select("tests")
    assert (test["state"], test["valid"]) == ("unfinished", 0)
    assert started.database.select("causes")[0]["label"] == "Unconfirmed"


def test_nothing_is_waited_for_if_the_failure_itself_is_a_rate_limit(start):
    """Also not before the search for an item that such a request may have created."""
    waits = []
    refused = answer(429, {"code": "plan_limit"}, "Retry-After: 120\r\n")

    def tested(is_new):
        return (answer(201, {"id": "J-1"}), True) if is_new else (refused, False)

    with ItemsApi(tested) as api:
        started = start(
            api.address, sleep=waits.append, **creating_case("status = 429", "plan_limit")
        )
        assert started.runner.prove(only_cause(started)) == "Verified"
        assert api.items == {}
    assert 120 not in waits


def test_time_runs_out_before_the_last_manual_undo(start):
    """Everything else worked, twice. The last change is still there, so nothing is proven."""
    moment, asked = 0.0, []
    times = {"m": (3, 2, "longest_effect_seconds = 0\n" + AUDIT)}
    with SettingsApi("m") as api:
        started = start(
            api.address,
            clock=lambda: moment,
            sleep=lambda _: None,
            **settings_case("m", times=times, manual="m"),
        )

        def user(question):
            nonlocal moment
            if "Please do this now" not in question:
                return True
            asked.append("Give" if "Give" in question else "Remove")
            if len(asked) == 8:
                moment = 3601.0  # the user left
                return False
            role = "cust-1001" if "in the working setup" in question else "cust-1002"
            api.values[role]["m"] = 1 - api.values[role]["m"]
            return True

        started.changes._ask = user
        started.runner.check_start()
        with pytest.raises(CaseStopped):
            started.runner.prove(only_cause(started))
        assert api.values == {"cust-1001": {"m": 0}, "cust-1002": {"m": 0}}
        assert not any(each.startswith("write") for each in api.sent)
    assert asked == ["Give", "Remove"] * 4
    assert states(started) == ["restored"] * 3 + ["not_restored"]
    tests = [(t["kind"], t["round"], t["valid"]) for t in started.database.select("tests")[2:]]
    assert tests == [("repair", 1, 1), ("break", 1, 1), ("repair", 2, 1), ("break", 2, 0)]
    (row,) = started.database.select("causes")
    assert row["label"] == "Unconfirmed"
    assert "break test" in row["label_reason"] and "undone" in row["label_reason"]


# --- Results and labels, with changes that are only made in the request

REPLIES = {
    U: (403, {"code": "other"}),
    R: (429, {"code": "slow_down"}, {"retry-after": "1"}),
}


def scripted(start, names, *parts, replies=REPLIES, **options) -> tuple[TableApi, list[float]]:
    """Each part lists the replies of one condition, in the order they are asked for."""
    waits, left = [], [each for part in parts for each in part]
    started = start(NOWHERE, sleep=waits.append, **with_headers(*names) | options)
    return TableApi(started, lambda bad: left.pop(0), replies), waits


PPP, FFF = [P] * 3, [F] * 3


def test_each_condition_has_its_own_three_waits(start):
    long = [R, P, P, R, U, F, F, R, P, U, P, P]
    round_1 = [FFF, long, FFF, PPP, [R, *FFF], PPP]
    api, waits = scripted(start, "a", [P] * 8, [F] * 8, *round_1, FFF, PPP, FFF, PPP, FFF, PPP)
    api.started.runner.check_start()
    cause = api.cause("a")
    assert api.started.runner.prove(cause) == "Verified"
    assert len(api.sent) == 62 == api.started.database.used(1)[0]
    assert [wait for wait in waits if wait] == [1] * 4
    first = api.started.database.select("tests", kind="repair", round=1)[0]["id"]
    rows = api.started.database.select("requests", test_id=first, purpose="test")
    results = [row["result"] for row in rows if row["result"]]
    assert Counter(results) == {P: 5, F: 2, U: 2}
    row = api.row(cause)
    tests = {t["id"]: (t["kind"], t["round"]) for t in api.started.database.select("tests")}
    assert tests[row["repair_test_id"]] == ("repair", 2)
    assert tests[row["break_test_id"]] == ("break", 2)
    assert work_out(api.started.database, cause)[0] == "Verified"
    assert len(api.sent) == 62


def test_a_failure_that_is_a_rate_limit_can_be_ruled_out(start):
    options = with_headers("a")
    change = options["change"]
    options["change"] = lambda text: change(text).replace("status = 403", "status = 429")
    options["failing"]["response"] = {"status": 429, "body": {"code": "permission_missing"}}
    replies = REPLIES | {F: (429, {"code": "permission_missing"}, {"retry-after": "120"})}
    api, waits = scripted(
        start,
        "a",
        *([P, P, P, U, P, P, P, P], [F, F, F, F, F, U, F, F]),
        *(FFF, [F, F, P, U, F, F], FFF),
        *(PPP, [P, P, F, U, P, P], PPP),
        replies=replies,
        **options,
    )
    api.started.runner.check_start()
    assert api.started.runner.prove(api.cause("a")) == "Ruled out"
    assert len(api.sent) == 16 + 2 * 12 and waits == []
    assert [t["valid"] for t in api.started.database.select("tests")] == [1] * 4


def test_a_reply_that_matches_both_checks_is_unclear_and_five_of_nine_are_not_enough(start):
    both = "both"
    options = with_headers("a")
    change = options["change"]

    def by_body(text):
        text = change(text).replace('exists = ["/orders"]', 'body = { "/ok" = true }')
        return text.replace("status = 403", "status = 200")

    options["working"]["response"] = {"status": 200, "body": {"ok": True, "code": "fine"}}
    failed = {"ok": False, "code": "permission_missing"}
    options["failing"]["response"] = {"status": 200, "body": failed}
    replies = {
        P: (200, {"ok": True, "code": "fine"}),
        F: (200, failed),
        both: (200, {"ok": True, "code": "permission_missing"}),
    }
    api, _ = scripted(
        start,
        "a",
        *(FFF, [both, both, F, F, F, F, both, P, F], FFF),
        *(PPP, PPP, PPP),
        replies=replies,
        **options | {"change": by_body},
    )
    cause = api.cause("a")
    assert api.started.runner.prove(cause) == "Unconfirmed"
    assert len(api.sent) == 15 + 9
    repair, breaks = api.started.database.select("tests")
    assert (repair["state"], repair["result"], repair["valid"]) == ("finished", U, 1)
    assert (breaks["result"], breaks["valid"]) == (P, 1)
    assert "unclear" in api.row(cause)["label_reason"]


def test_drift_at_the_very_end_keeps_only_the_labels_that_were_complete(start):
    good = [FFF, PPP, FFF, PPP, FFF, PPP]
    api, _ = scripted(start, "ab", *good, *good, *good, *good[:3], *(PPP, FFF, FFF))
    pair, single = api.cause("a", "b"), api.cause("a")
    assert api.started.runner.prove(pair) == "Verified"
    with pytest.raises(CaseStopped):
        api.started.runner.prove(single)
    tests = api.started.database.select("tests")
    assert [test["valid"] for test in tests] == [1] * 7 + [0]
    assert tests[-1]["result"] == F
    assert api.row(pair)["label"] == "Verified" and api.row(single)["label"] == "Unconfirmed"
    sent = len(api.sent)
    with pytest.raises(CaseStopped):
        api.started.runner.prove(api.cause("b"))
    assert len(api.sent) == sent


# --- What a mistake here would leave behind


def test_a_change_that_removes_the_marker_is_refused(start):
    """Without the marker, an item whose reply is lost could never be found again."""
    options = creating_case()
    options["failing"]["request"]["body"] = {"name": "{marker}"}
    options["working"]["request"]["body"] = {"marker": "{marker}"}
    change = options["change"]
    options["change"] = lambda text: (
        change(text) + ('\n[[changes]]\nkind = "request"\npath = "/request/body/name"\n')
    )
    with SmallServer() as api:
        with pytest.raises(Refused, match="would remove {marker} from the tested request"):
            start(api.address, **options)
        assert api.requests == []


def test_a_cleanup_is_not_repeated_after_the_user_stops_the_program(start):
    options = creating_case()
    change = options["change"]
    options["change"] = lambda text: change(text).replace(
        "finished_when_seen = true\nlongest_effect_seconds = 8", ""
    )

    asked = []

    def stop(question):
        asked.append(question)
        if len(asked) == 1:
            raise KeyboardInterrupt
        return "the audit log"  # if it asks again, the answer must not start another cleanup

    with ItemsApi(lambda is_new: (answer(201, {"id": "J-1"}), True)) as api:

        def lost(number):
            raise OSError  # no reply, and the item is still there

        api.can_remove = lost
        started = start(api.address, ask_text=stop, sleep=lambda _: None, **options)
        with pytest.raises(KeyboardInterrupt):
            started.runner.check_start()
        assert api.sent.count("DELETE") == 1
        with pytest.raises(Blocked):
            started.send("working")
    assert states(started) == ["unknown"]


def test_a_success_reply_and_a_seen_effect_do_not_end_an_operation(start):
    """The API may still be working on it, and its own status check says so."""
    times = {"a": (0, 2, AUDIT + STATUS)}
    with SettingsApi("a") as api:
        looks = iter([0, 0, 1, 1, 1, 1])  # original, not yet changed, and then it is

        def respond():
            head = api.requests[-1].split(b"\r\n")[0].decode()
            api.sent.append(head.split(" ")[0])
            if "/operations/" in head:
                yield answer(200, {"state": "running"})
            elif head.startswith("PUT"):
                yield answer(202, {})
            elif "/settings/" in head:
                yield answer(200, {"value": next(looks)})
            else:
                yield FAILED

        api.replies = [respond]
        started = start(api.address, sleep=lambda _: None, **settings_case("a", times=times))
        with pytest.raises(CaseStopped):
            started.runner.prove(only_cause(started))
        assert api.sent.count("PUT") == 1
    assert states(started) == ["unknown"]


@pytest.mark.parametrize("was_nothing_done", [True, False])
def test_a_manual_change_that_may_still_happen_is_not_called_undone(start, was_nothing_done):
    """The user may say no because the page of the provider gave no answer."""
    times = {"m": (0, 2, AUDIT)}
    with SettingsApi("m") as api:
        started = start(
            api.address,
            sleep=lambda _: None,
            **settings_case("m", times=times, manual="m"),
        )

        def user(question):
            if "Please do this now" in question:
                return False
            return was_nothing_done if "sure that nothing" in question else True

        started.changes._ask = user
        if was_nothing_done:
            assert started.runner.prove(only_cause(started)) == "Unconfirmed"
        else:
            with pytest.raises(CaseStopped):
                started.runner.prove(only_cause(started))
    assert set(states(started)) == {"restored" if was_nothing_done else "unknown"}


@pytest.mark.parametrize("uptime", [5, 200])
@pytest.mark.parametrize("has_restarted", [False, True])
def test_restore_does_not_trust_the_date(tmp_path, database, uptime, has_restarted):
    """Only the time since the change, or since the computer started, is sure to have passed."""
    options = settings_case("a", times={"a": (0, 1, "longest_effect_seconds = 100\n")})
    with SettingsApi("a") as api:

        def lost(values, name, value):
            raise OSError

        api.write = lost
        began = 9000.0
        started = StartedCase(
            tmp_path / "case",
            database,
            api.address,
            clock=lambda: began,
            sleep=lambda _: None,
            **options,
        )
        test = started.approve_test("check /settings/a", "apply /settings/a", "undo /settings/a")
        started.changes.hold("failing", ["/settings/a"])
        assert not started.changes.make(test, "failing", "/settings/a")
        found = check_restored(
            started.case,
            1,
            database,
            TOKENS,
            lambda _: True,
            lambda _: "",
            now=lambda: 9e9,  # the date is far in the future
            clock=lambda: uptime if has_restarted else began + uptime,
        )
    assert list(found.values()) == [uptime == 200]


def test_the_reserve_has_time_for_both_waits_after_the_user_settled_something(start):
    """The change and its undo both get no reply, and the audit log says that each has ended."""
    moment, wait = 0.0, 10

    def sleep(seconds):
        nonlocal moment
        moment += seconds

    with SettingsApi("a") as api:

        def lost(values, name, value):
            nonlocal moment
            values[name] = value
            moment += 1
            raise OSError

        api.write = lost
        started = start(
            api.address,
            clock=lambda: moment,
            sleep=sleep,
            ask_text=lambda _: "the audit log",
            **settings_case("a", times={"a": (wait, 1, AUDIT)}),
        )
        test = started.approve_test("check /settings/a", "apply /settings/a", "undo /settings/a")
        (definition,) = [c for c in started.case.rules.changes if c.setup == "failing"]
        # Just enough: what is held for undoing, one look before the change, and the change
        moment = 3600 - reserve_for(definition)[1] - 1
        started.changes.hold("failing", ["/settings/a"])
        assert not started.changes.make(test, "failing", "/settings/a")
        assert started.changes.undo_all()
    assert states(started) == ["restored"] and moment <= 3600


# --- A server setting first and a manual one second, in one confirmed group

SAME = (0, 2, "longest_effect_seconds = 0\n" + AUDIT)


def linked_case(settling: str = SAME[2]) -> dict:
    """Setting `a` is changed by the program, and then `m` by the user."""
    return settings_case("am", ("am",), times={"a": (0, 2, settling), "m": SAME}, manual="m")


class Linked:
    """Runs the change and the undo of both settings, with a user who does what is asked."""

    def __init__(self, start, api, settling=SAME[2], **options):
        self.api, self.asked = api, []
        self.when_undoing = lambda: None  # while the user is busy with the manual undo
        self.does_undo = True
        self.started = start(
            api.address,
            sleep=lambda _: None,
            ask_text=lambda question: self.asked.append("settle") or "",
            **options,
            **linked_case(settling),
        )
        self.started.changes._ask = self.user
        steps = [f"{step} /settings/a" for step in ("check", "apply", "undo")]
        self.test = self.started.approve_test(*steps, "check /settings/m", "tested")
        self.started.changes.hold("failing", ["/settings/a", "/settings/m"])

    def user(self, question):
        values = self.api.values["cust-1002"]
        if "Give the permission" in question:
            values["m"] = 1
        elif "Remove the permission" in question:
            self.asked.append("undo m")
            self.states_when_asked = states(self.started)
            self.sent_when_asked = list(self.api.sent)
            if self.does_undo:
                values["m"] = 0
            self.when_undoing()
        return True

    def make(self):
        return [
            self.started.changes.make(self.test, "failing", f"/settings/{name}") for name in "am"
        ]

    def restore(self):
        found = check_restored(
            self.started.case, 1, self.started.database, TOKENS, lambda _: True, lambda _: ""
        )
        return list(found.values())


def test_a_linked_target_is_restored_only_after_a_check_of_everything(start):
    with SettingsApi("am") as api:
        linked = Linked(start, api)
        assert linked.make() == [True, True]
        before = len(api.sent)
        assert linked.started.changes.undo_all()
        assert api.sent[before:] == ["write a", "check a", "check m", "check a", "check m"]
        assert linked.sent_when_asked[before:] == ["write a", "check a"]  # the server came first
        assert linked.states_when_asked == ["not_restored", "undoing"]
        used = [row for row in linked.started.rows() if row["limit_used"] == "reserve"]
        definitions = [c for c in linked.started.case.rules.changes if c.setup == "failing"]
        assert len(used) <= reserve_for_all(definitions)[0]
        assert api.values["cust-1002"] == {"a": 0, "m": 0}
    assert states(linked.started) == ["restored", "restored"]
    assert linked.started.limits.held_for_undo() == (0, 0)


def test_undoing_the_manual_change_can_change_the_server_setting_again(start):
    with SettingsApi("am") as api:
        linked = Linked(start, api)
        linked.make()
        linked.when_undoing = lambda: api.values["cust-1002"].update(a=1)
        assert not linked.started.changes.undo_all()
        assert states(linked.started) == ["not_restored", "not_restored"]
        with pytest.raises(Blocked):
            linked.started.send("failing")
        order = [each["difference_id"] for each in leftovers(linked.started.database, 1)]
        assert order == [linked.started.difference_ids[f"/settings/{name}"] for name in "am"]
        assert linked.restore() == [False, True]
        assert states(linked.started) == ["not_restored", "not_restored"]
        api.values["cust-1002"]["a"] = 0
        assert linked.restore() == [True, True]
    assert states(linked.started) == ["restored", "restored"]


@pytest.mark.parametrize("problem", ["it does nothing", "no answer"])
def test_the_target_stays_blocked_if_the_server_undo_fails_before_the_manual_one(start, problem):
    with SettingsApi("am") as api:
        settling = AUDIT if problem == "no answer" else SAME[2]
        linked = Linked(start, api, settling=settling)
        linked.make()

        def write(values, name, value):
            if problem == "no answer":
                raise OSError

        api.write = write
        assert not linked.started.changes.undo_all()
        assert linked.asked[-1] == "undo m" and api.values["cust-1002"] == {"a": 1, "m": 0}
        expected = "unknown" if problem == "no answer" else "not_restored"
        assert states(linked.started) == [expected, "not_restored"]
        with pytest.raises(Blocked, match="whodiffit restore 1"):
            linked.started.send("failing")
        assert linked.restore()[0] is False
    assert "restored" not in states(linked.started)


def test_a_server_change_that_nobody_is_sure_of_is_undone_before_the_manual_one(start):
    with SettingsApi("am") as api:
        linked = Linked(start, api, settling=AUDIT)
        changes = linked.started.changes
        assert changes.make(linked.test, "failing", "/settings/a")
        assert changes.make(linked.test, "failing", "/settings/m")
        changes._save(changes._open[0], "unknown")
        assert not changes.undo_all()
    assert linked.asked == ["settle", "undo m"]
    assert states(linked.started) == ["unknown", "not_restored"]


def test_the_server_setting_stays_blocked_if_the_manual_change_is_not_undone(start):
    with SettingsApi("am") as api:
        linked = Linked(start, api)
        linked.make()
        linked.does_undo = False
        assert not linked.started.changes.undo_all()
        assert api.values["cust-1002"] == {"a": 0, "m": 1}
        assert states(linked.started) == ["not_restored", "not_restored"]
        api.values["cust-1002"]["m"] = 0
        assert linked.restore() == [True, True]
    assert states(linked.started) == ["restored", "restored"]


def test_stopping_at_the_manual_undo_does_not_unblock_the_server_setting(start):
    def stop():
        raise KeyboardInterrupt

    with SettingsApi("am") as api:
        linked = Linked(start, api)
        linked.make()
        linked.when_undoing = stop
        with pytest.raises(KeyboardInterrupt):
            linked.started.changes.undo_all()
        assert not linked.started.changes.undo_all()
    assert states(linked.started) == ["not_restored", "undoing"]


def test_the_case_says_how_to_put_back_a_linked_change(start):
    with SettingsApi("am") as api:
        started = start(api.address, sleep=lambda _: None, **linked_case())

        def user(question):
            if "Please do this now" in question and "Give" in question:
                api.values["cust-1002"]["m"] = 1
            return True

        started.changes._ask = user
        started.runner.check_start()
        with pytest.raises(CaseStopped, match="whodiffit restore 1"):
            started.runner.prove(only_cause(started))
    assert states(started)[-2:] == ["not_restored", "not_restored"]


def test_the_last_check_of_everything_is_held_back_too(start):
    with SettingsApi("am") as api:
        started = start(api.address, **linked_case())
        definitions = [c for c in started.case.rules.changes if c.setup == "failing"]
        one_by_one = [reserve_for(each) for each in definitions]
        started.changes.hold("failing", ["/settings/a", "/settings/m"])
        requests, seconds = started.limits.held_for_undo()
        assert requests == sum(n for n, _ in one_by_one) + 2  # one check for each setting
        assert seconds == sum(s for _, s in one_by_one) + 2 * 2  # and its timeout
        server = [each for each in definitions if each.kind == "server"] * 2
        assert reserve_for_all(server)[0] == 2 * reserve_for(server[0])[0]  # nobody is asked


def test_no_time_for_the_last_check_keeps_the_target_blocked(start):
    moment = 0.0

    def leave():
        nonlocal moment
        moment = 3600 - 3.0  # enough for the check of the manual change, but not for all

    with SettingsApi("am") as api:
        linked = Linked(start, api, clock=lambda: moment)
        linked.make()
        linked.when_undoing = leave
        read = api.values["cust-1002"].get
        send = linked.started.sender.send

        def slow(planned, **row):
            nonlocal moment
            sent = send(planned, **row)
            moment += 1.5 * (moment > 0)
            return sent

        linked.started.sender.send = slow
        assert not linked.started.changes.undo_all()
        assert (read("a"), read("m")) == (0, 0)
    assert states(linked.started) == ["not_restored", "not_restored"]


def test_the_user_sees_how_many_requests_the_last_check_can_add(start):
    most = []
    for manual in ("", "m"):
        times = {"a": SAME, "m": SAME}
        started = start(NOWHERE, **settings_case("am", ("am",), times=times, manual=manual))
        started._answers.append(False)
        assert started.runner.prove(only_cause(started)) == "Unconfirmed"
        most.append(int(re.search(r"sends at most (\d+)", started.shown[-1])[1]))
    assert most[1] == most[0] + 2

"""Settling a lost reply by asking the API what became of that exact request."""

import json
import re
import time

import pytest
from practice_shop import creating, states
from small_server import SmallServer, reply
from started_case import REGION, TOKENS, with_change

from whodiffit.case import CaseError
from whodiffit.runner.changes import check_restored, reserve_for
from whodiffit.runner.guard import Blocked, Planned
from whodiffit.runner.runner import CaseStopped

NOWHERE = "http://127.0.0.1:9"
SHORT = 0.3
STATUS = (
    'status_check = { request = { method = "GET", '
    'path = "/v1/operations/{operation}" }, state_at = "/state", ended = ["done", "cancelled"] }'
)


def value(text: str) -> bytes:
    return reply(json.dumps({"value": text}).encode())


def state(text: str) -> bytes:
    return reply(json.dumps({"state": text}).encode())


def lost():
    time.sleep(2 * SHORT)
    yield b""


def asking(text: str) -> str:
    """The change of the region, with a status check and nothing else that settles it."""
    text = with_change(timeout_seconds=SHORT)(text)
    start = text.index('kind = "server"')
    end = text.index("[[changes]]", start)
    part = text[start:end].replace('audit_log = "Admin page, Audit log"', STATUS)
    part = part.replace(
        'body = { value = "{value}" } }',
        'headers = { idempotency-key = "{operation}" }, body = { value = "{value}" } }',
    )
    return text[:start] + part + text[end:]


def names_sent(server) -> list[tuple[str, str]]:
    """The method, and the name of the operation in the header or path, if there is one."""
    found = []
    for request in server.requests:
        name = re.search(rb"whodiffit-[a-z]{12}", request)
        found.append((request.split()[0].decode(), name and name[0].decode()))
    return found


def change_region(started) -> bool:
    names = [f"{step} {REGION}" for step in ("check", "apply", "undo", "status")]
    test = started.approve_test(*names, "tested")
    started.changes.hold("failing", [REGION])
    return started.changes.make(test, "failing", REGION)


def settled_by(started) -> list[str]:
    changes = started.database.select("changes")
    return [json.loads(c["settled_by"].text)["by"] for c in changes if c["settled_by"]]


def test_a_lost_reply_is_settled_by_the_status_of_that_request(start):
    answers = (
        *(value("us"), lost, value("eu")),  # read, change, and the look at it
        *(state("running"), state("done"), value("eu")),
        *(value("us"), value("us")),  # undo it, and check
    )
    with SmallServer(*answers) as server:
        started = start(server.address, change=asking)
        assert not change_region(started)
        assert started.changes.undo_all()
        sent = names_sent(server)
    assert states(started) == ["restored"]
    methods = [method for method, _ in sent]
    assert methods == ["GET", "PUT", "GET", "GET", "GET", "GET", "PUT", "GET"]
    changed, undone = sent[1][1], sent[6][1]
    assert changed and undone and changed != undone  # each request has its own name
    assert sent[3][1] == sent[4][1] == changed


def test_a_lost_undo_is_settled_by_its_own_name(start):
    answers = (value("us"), value("eu"), value("eu"), lost, value("us"), state("done"), value("us"))
    with SmallServer(*answers) as server:
        started = start(server.address, change=asking)
        assert change_region(started)
        assert started.changes.undo_all()
        sent = names_sent(server)
    assert sent[1][1] != sent[3][1] == sent[5][1]
    assert states(started) == ["restored"] and settled_by(started) == ["the API"]


@pytest.mark.covers("Rule 4")
@pytest.mark.parametrize(
    "answer",
    [
        state("running"),
        state("Done"),
        reply(b'{"state": true}'),
        reply(b'{"other": "done"}'),
        reply(b'{"state": "done"}', "404 Not Found"),
        reply(b'{"state": "done"}', "500 Internal Server Error"),
        reply(b"done"),
        lost,
    ],
    ids=["running", "capitals", "type", "missing", "not found", "error", "no JSON", "no reply"],
)
def test_any_other_answer_settles_nothing(start, answer):
    """An operation that the API does not know may still arrive there later."""
    with SmallServer(value("us"), lost, value("us"), answer) as server:
        started = start(server.address, change=asking)
        assert not change_region(started)
        assert not started.changes.undo_all()
        assert [method for method, _ in names_sent(server)].count("PUT") == 1
        assert states(started) == ["unknown"] and settled_by(started) == []
        with pytest.raises(Blocked):
            started.send("failing")


@pytest.mark.covers("Rule 12")
def test_the_reserve_has_room_for_the_status_checks(start):
    """The longest way: both replies are lost, and each status needs every check."""
    slow = [state("running"), state("done")]
    answers = (
        *(value("us"), lost, value("eu"), *slow, value("eu")),
        *(lost, value("us"), *slow, value("eu"), value("us")),
    )
    with SmallServer(*answers) as server:
        started = start(server.address, change=asking)
        assert not change_region(started)
        assert started.changes.undo_all()
    (definition,) = [c for c in started.case.rules.changes if c.kind == "server"]
    used = [row for row in started.rows() if row["limit_used"] == "reserve"]
    assert len(used) == 10 <= reserve_for(definition)[0]
    assert reserve_for(definition)[0] == 1 + 2 + 3 + 2 * 2


def test_the_runner_asks_for_approval_of_the_status_check(start):
    with SmallServer(reply(b'{"code": "other"}', "403 Forbidden")) as server:
        started = start(server.address, change=asking)
        (unit,) = [u for u in started.runner.units if u.differences[0].path == REGION]
        with pytest.raises(CaseStopped):
            started.runner.prove(started.runner.add_cause([unit], "agent"))
    assert f"status {REGION}" in started.shown[-1]
    assert "/v1/operations/whodiffit-operationabc" in started.shown[-1]
    assert "each request gets its own 12 random letters" in started.shown[-1]


@pytest.mark.parametrize(("answer", "is_back"), [(state("done"), True), (state("running"), False)])
def test_restore_asks_for_the_status_once(start, answer, is_back):
    with SmallServer(value("us"), lost, value("us"), state("running")) as server:
        started = start(server.address, change=asking)
        assert not change_region(started) and not started.changes.undo_all()
        name = names_sent(server)[1][1]
        server.replies = [answer, value("us")]
        shown, before = [], len(server.requests)

        def ask(question):
            shown.append(question)
            return True

        found = check_restored(started.case, 1, started.database, TOKENS, ask, lambda question: "")
        sent = names_sent(server)[before:]
    assert list(found.values()) == [is_back]
    assert sent[0] == ("GET", name)
    assert len(sent) == (2 if is_back else 1)
    assert "/v1/operations/" in "".join(shown)
    assert states(started) == ["restored" if is_back else "unknown"]


def creating_with_status(text_of_item: str) -> dict:
    options = creating(settling="", timeout=SHORT)
    change = options["change"]
    for role in ("working", "failing"):
        options[role]["request"]["headers"]["idempotency-key"] = "{operation}"

    def with_status(text: str) -> str:
        text = change(text)
        start, end = text.index("[created_item]"), text.index("[pass]")
        part = text[start:end].replace('audit_log = "Admin page, Audit log"', STATUS)
        part = part.replace('orders/{id}" }', f'orders/{{id}}"{text_of_item} }}')
        return text[:start] + part + text[end:]

    return options | {"change": with_status}


NAMED = ', headers = { idempotency-key = "{operation}" }'


def test_a_lost_reply_about_an_item_is_settled_too(start):
    none = reply(b'{"orders": []}')
    with SmallServer(lost, none, state("cancelled"), none) as server:
        started = start(server.address, timeout=SHORT, **creating_with_status(NAMED))
        test = started.approve_test("tested", "find item", "remove item", "status item")
        sent = started.changes.send_tested(Planned("failing"), test, purpose="test")
        assert sent.reply.timed_out
        requests = server.requests
        assert len(requests) == 4
        name = re.search(rb"idempotency-key: (whodiffit-[a-z]{12})", requests[0])[1]
        assert name in requests[2].split(b"\r\n")[0]
        assert name not in requests[0].split(b"\r\n\r\n")[1]  # the marker is another name
    assert states(started) == ["restored"] and settled_by(started) == ["the API"]


@pytest.mark.parametrize(
    ("old", "new", "words"),
    [
        ("/v1/operations/{operation}", "/v1/operations/last", "must contain {operation}"),
        ('ended = ["done", "cancelled"]', "ended = []", "ended"),
        ('request = { method = "GET"', 'request = { method = "POST"', "a check must use GET"),
        ('idempotency-key = "{operation}"', 'idempotency-key = "1"', "must contain"),
        ("{operation}", "{marker}", "must contain {operation}"),
    ],
)
def test_a_status_check_that_cannot_work_is_refused(start, old, new, words):
    with pytest.raises(CaseError, match=words):
        start(NOWHERE, change=lambda text: asking(text).replace(old, new))


def test_a_status_check_of_an_item_needs_the_name_in_both_requests(start):
    with pytest.raises(CaseError, match="must contain"):
        start(NOWHERE, **creating_with_status(""))
    options = creating_with_status(NAMED)
    options["working"]["request"]["headers"].pop("idempotency-key")
    with pytest.raises(CaseError, match="must contain {operation}"):
        start(NOWHERE, **options)


def test_a_manual_change_has_no_status_check(start):
    with pytest.raises(CaseError, match="a manual change sends no request"):
        start(
            NOWHERE,
            change=lambda text: text.replace("what_to_do =", f"{STATUS}\nwhat_to_do ="),
        )

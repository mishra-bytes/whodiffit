"""What the guard refuses. The server on the other side must then receive nothing."""

import copy
import json
import unicodedata
from dataclasses import replace

import httpx2
import pytest
from made_up_case import setups
from practice_shop import creating
from small_server import SmallServer
from started_case import REGION, TOKENS, StartedCase

from whodiffit.case import CaseError
from whodiffit.db import open_database
from whodiffit.redact import UnsafeValue
from whodiffit.runner import http
from whodiffit.runner.changes import target_of
from whodiffit.runner.guard import (
    Declined,
    Item,
    ItemNotCertain,
    Planned,
    Refused,
    check_network,
    fill,
    item_in_reply,
    leaves,
)

VERSION = "/request/headers/x-api-version"


@pytest.fixture
def server():
    with SmallServer() as small:
        yield small


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


@pytest.fixture
def start(tmp_path, database, server):
    def start_case(**options) -> StartedCase:
        return StartedCase(tmp_path / "case", database, server.address, **options)

    return start_case


def with_body(body):
    """Both setups, with a tested request that has a body."""
    pair = setups()
    for setup in pair:
        setup["request"] |= {"method": "POST", "body": copy.deepcopy(body)}
    return dict(zip(("working", "failing"), pair, strict=True))


def test_a_listed_value_that_is_a_name_in_the_approval_is_refused(start, server):
    """The questions to the user could not be written, because the name would be hidden."""
    for name in ("address", "templates"):
        with pytest.raises(UnsafeValue, match="Use a different test value"):
            start(change=lambda text, name=name: f'hidden_values = ["{name}"]\n{text.lstrip()}')
    assert server.requests == []


# --- Something changes the request after it was built

ORDERS = b"/v1/customers/cust-1001/orders"


def rebuilt(request, **changes):
    parts = {
        "method": request.method,
        "url": request.url,
        "headers": request.headers.raw,
        "content": request.content,
    }
    return httpx2.Request(**(parts | changes))


def to_address(address):
    return lambda request: rebuilt(request, url=address.format(port=request.url.port))


def to_path(path):
    return lambda request: rebuilt(request, url=request.url.copy_with(raw_path=path))


def with_headers(change):
    return lambda request: rebuilt(request, headers=change(list(request.headers.raw)))


def with_content(content):
    return lambda request: rebuilt(request, content=content)


TRICKS = {
    "user name": to_address("http://someone@127.0.0.1:{port}/v1/customers/cust-1001/orders"),
    "backslash": to_address("http://127.0.0.1:{port}\\@localhost/v1/customers/cust-1001/orders"),
    "other host": to_address("http://localhost:{port}/v1/customers/cust-1001/orders"),
    "lookalike host": to_address("http://l\u043ecalhost:{port}/v1/customers/cust-1001/orders"),
    "other port": to_address("http://127.0.0.1:1/v1/customers/cust-1001/orders"),
    "other scheme": to_address("https://127.0.0.1:{port}/v1/customers/cust-1001/orders"),
    "dots": to_path(b"/v1/customers/cust-1001/orders/../settings"),
    "encoded dots": to_path(b"/v1/customers/cust-1001/%2e%2e/orders"),
    "encoded slash": to_path(b"/v1/customers/cust-1001%2forders"),
    "backslash in the path": to_path(b"/v1/customers\\cust-1001/orders"),
    "empty part": to_path(b"/v1//customers/cust-1001/orders"),
}
WRONG_CUSTOMER = {
    "customer in the path": to_path(ORDERS.replace(b"1001", b"1002")),
    "encoded customer": to_path(ORDERS.replace(b"cust-1001", b"cust%2D1002")),
}
EXTRA_PARTS = {
    "extra query": to_path(ORDERS + b"?admin=1"),
    "empty query": to_path(ORDERS + b"?"),
    "extra header": with_headers(lambda all_: [*all_, (b"x-admin", b"1")]),
    "missing header": with_headers(lambda all_: [h for h in all_ if h[0] != b"x-sent-at"]),
    "repeated header": with_headers(lambda all_: [*all_, (b"x-sent-at", b"now")]),
    "other method": lambda request: rebuilt(request, method="DELETE"),
    "extra body field": with_content(b'{"item":"mug","count":1,"admin":true}'),
    "other body type": with_content(b'{"item":"mug","count":"1"}'),
    "no body": with_content(b""),
}
REPEATED_NAMES = {
    "repeated name": with_content(b'{"item":"mug","item":"mug","count":1}'),
}
OTHER_HOST_HEADER = {
    "other Host": with_headers(lambda all_: [(b"host", b"evil.test"), *all_[1:]]),
    "second Host": with_headers(lambda all_: [*all_, (b"host", b"evil.test")]),
}


def assert_refused(start, server, database, monkeypatch, change, from_call):
    """`from_call` 2 changes only what the last check sees, after the first one passed."""
    started = start(**with_body({"item": "mug", "count": 1}))
    build, calls = http.build, 0

    def changed(expected):
        nonlocal calls
        calls += 1
        return change(build(expected)) if calls >= from_call else build(expected)

    monkeypatch.setattr(http, "build", changed)
    with pytest.raises(Refused):
        started.send()
    assert server.connections == 0
    assert len(started.rows()) == from_call - 1  # refused by the first check: nothing is counted


@pytest.mark.covers("SE-01")
@pytest.mark.parametrize("from_call", [1, 2])
@pytest.mark.parametrize("change", TRICKS.values(), ids=TRICKS)
def test_address_tricks_are_refused(start, server, database, monkeypatch, change, from_call):
    assert_refused(start, server, database, monkeypatch, change, from_call)


@pytest.mark.covers("SE-02")
@pytest.mark.parametrize("from_call", [1, 2])
@pytest.mark.parametrize("change", WRONG_CUSTOMER.values(), ids=WRONG_CUSTOMER)
def test_the_wrong_customer_is_refused(start, server, database, monkeypatch, change, from_call):
    assert_refused(start, server, database, monkeypatch, change, from_call)


@pytest.mark.covers("SE-03")
@pytest.mark.parametrize("from_call", [1, 2])
@pytest.mark.parametrize("change", EXTRA_PARTS.values(), ids=EXTRA_PARTS)
def test_anything_extra_or_missing_is_refused(
    start, server, database, monkeypatch, change, from_call
):
    assert_refused(start, server, database, monkeypatch, change, from_call)


@pytest.mark.covers("SE-04")
@pytest.mark.parametrize("from_call", [1, 2])
@pytest.mark.parametrize("change", REPEATED_NAMES.values(), ids=REPEATED_NAMES)
def test_a_repeated_name_is_refused(start, server, database, monkeypatch, change, from_call):
    assert_refused(start, server, database, monkeypatch, change, from_call)


@pytest.mark.covers("SE-05")
@pytest.mark.parametrize("from_call", [1, 2])
@pytest.mark.parametrize("change", OTHER_HOST_HEADER.values(), ids=OTHER_HOST_HEADER)
def test_another_host_header_is_refused(start, server, database, monkeypatch, change, from_call):
    assert_refused(start, server, database, monkeypatch, change, from_call)


@pytest.mark.covers("SE-04")
def test_a_repeated_name_that_the_template_would_allow_is_refused(start, monkeypatch):
    """Even if both sides agree on the text, a server may read the second value."""
    started = start(**with_body({"item": "mug"}))
    fill = http.fill

    def twice(*args):
        body = b'{"item":"mug","item":"cup"}'
        expected = fill(*args)
        headers = {**dict(expected.headers), "content-length": str(len(body))}
        return replace(expected, body=body, headers=tuple(sorted(headers.items())))

    monkeypatch.setattr(http, "fill", twice)
    with pytest.raises(Refused, match="twice"):
        started.send()


def test_the_unchanged_request_is_sent(start, server):
    """Without this, the tests above could pass because nothing is ever sent."""
    started = start(**with_body({"item": "mug", "count": 1}))
    assert started.send().reply.status == 200
    (request,) = server.requests
    assert request.startswith(b"POST /v1/customers/cust-1001/orders HTTP/1.1\r\n")
    assert request.endswith(b'\r\n\r\n{"item":"mug","count":1}')


# --- A trick that is already in the case files


@pytest.mark.covers("SE-01")
@pytest.mark.parametrize(
    "path",
    [
        "/v1/../admin",
        "/v1/%2e%2e/admin",
        "/v1/%2E./admin",
        "/v1/a%2fb",
        "/v1/a%5cb",
        "/v1/a\\b",
        "//evil.test/v1",
        "/v1/%zz",
        "/v1/caf\u00e9",
        "/v1/a b",
        "/v1/a\r\nHost: evil.test",
    ],
)
def test_a_trick_in_a_template_is_refused_before_the_question(start, server, path, database):
    pair = setups()
    for setup in pair:
        setup["request"]["path"] = path
    with pytest.raises(Refused):
        start(working=pair[0], failing=pair[1])
    assert server.connections == 0
    assert [row["kind"] for row in database.select("approvals")] == ["access"]


@pytest.mark.covers("SE-05")
@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "evil.test"},
        {"Content-Length": "5"},
        {"transfer-encoding": "chunked"},
        {"x-note": "a\r\nx-admin: 1"},
        {"x-note\r\nx-admin": "1"},
        {"authorization": "Bearer something-else"},
    ],
)
def test_a_header_that_could_hide_another_request_is_refused(start, server, headers):
    pair = setups()
    pair[0]["request"]["headers"] |= headers
    with pytest.raises((Refused, CaseError)):
        start(working=pair[0])
    assert server.connections == 0


@pytest.mark.covers("SE-12")
def test_a_resource_that_is_not_listed_is_refused(start, server):
    def listed(text):
        return text.replace(
            'credential = { name = "CUSTOMER_A_TOKEN" }',
            'credential = { name = "CUSTOMER_A_TOKEN" }\nresources = { order = "test-001" }',
        )

    pair = setups()
    pair[0]["request"]["path"] += "/{resource:order}"
    assert start(change=listed, working=pair[0]).send().reply.status == 200
    assert b"/orders/test-001 " in server.requests[0]
    pair[0]["request"]["path"] += "/{resource:invoice}"
    with pytest.raises(Refused, match="resource"):
        start(change=listed, working=pair[0])
    assert server.connections == 1


# --- The other customer


@pytest.mark.covers("SE-11")
@pytest.mark.parametrize(
    "part",
    [
        {"headers": {"x-note": "for cust-1001"}},
        {"headers": {"x-note": "made-up-token-for-1001"}},
        {"headers": {"x-note": "bWFkZS11cC10b2tlbi1mb3ItMTAwMQ=="}},
        {"query": {"customer": "cust-1001"}},
        {"query": {"both": ["ok", "xcust-1001x"]}},
        {"path": "/v1/customers/cust-1001/orders"},
        {"path": "/v1/customers/cust%2d1001/orders"},
        {"method": "POST", "body": {"nested": [{"for": "cust-1001"}]}},
        {"method": "POST", "body": {"cust-1001": 1}},
    ],
)
def test_nothing_of_the_other_customer_is_sent(start, server, part):
    _, failing = setups()
    failing["request"] = failing["request"] | part
    started = start(failing=failing)
    with pytest.raises(Refused, match="other customer"):
        started.send("failing")
    assert server.connections == 0
    assert started.rows() == []


# As it is, as base64, and with characters written as codes in an address or in JSON.
PROVIDER_KEY = "made-up-key/orchid 732"
IN_BASE64 = "bWFkZS11cC1rZXkvb3JjaGlkIDczMg=="


@pytest.mark.parametrize("mode", ["ai", "no-ai"])
@pytest.mark.parametrize(
    "part",
    [
        {"headers": {"x-note": f"for {PROVIDER_KEY}"}},
        {"headers": {"x-api-key": IN_BASE64}},
        {"query": {"key": PROVIDER_KEY}},
        {"path": "/v1/made%2dup%2Dkey%2forchid%20732/orders"},
        {"method": "POST", "body": {"nested": [{"key": PROVIDER_KEY}]}},
        {"method": "POST", "body": {PROVIDER_KEY: 1}},
    ],
)
def test_a_case_with_the_key_of_the_ai_provider_is_refused(start, server, database, part, mode):
    """Someone copied the wrong key into a request of the case."""
    _, failing = setups()
    failing["request"] = failing["request"] | part
    with pytest.raises(Refused, match="key of the AI provider") as refused:
        start(failing=failing, ai_key=PROVIDER_KEY, mode=mode)
    assert "orchid" not in str(refused.value)
    assert "orchid" not in "".join(database._connection.iterdump())
    assert server.connections == 0


def test_the_last_check_also_refuses_the_key_of_the_ai_provider(start, server):
    """Whatever put it into the request."""
    started = start(ai_key=PROVIDER_KEY)
    started.sender.new_credential = f"x{PROVIDER_KEY}"
    with pytest.raises(Refused, match="key of the AI provider"):
        started.send("failing")
    assert server.connections == 0 and started.rows() == []


@pytest.mark.covers("SE-11")
def test_a_short_id_of_the_other_customer_is_refused_as_a_whole_value(start, server):
    def short(text):
        return text.replace('"cust-1001"', '"41"').replace('"cust-1002"', '"42"')

    _, failing = setups()
    failing["request"]["query"] = {"page": "141"}  # only contains it
    assert start(change=short, failing=failing).send("failing").reply.status == 200
    failing["request"]["query"] = {"page": "41"}
    with pytest.raises(Refused, match="other customer"):
        start(change=short, failing=failing).send("failing")
    assert server.connections == 1


@pytest.mark.covers("SE-11")
@pytest.mark.parametrize("theirs", ["k\u00fcnde-1001", "k\u00fc1"], ids=["long", "short"])
@pytest.mark.parametrize("listed_as", ["NFC", "NFD"])
def test_an_id_with_accents_is_refused_in_both_forms_of_unicode(start, server, theirs, listed_as):
    def with_accents(text):
        return text.replace('"cust-1001"', json.dumps(unicodedata.normalize(listed_as, theirs)))

    for form in ("NFC", "NFD"):
        _, failing = setups()
        item = unicodedata.normalize(form, theirs)
        failing["request"] |= {"method": "POST", "body": {"item": item}}
        with pytest.raises(Refused, match="other customer"):
            start(change=with_accents, failing=failing).send("failing")
    assert server.connections == 0


def test_an_own_id_may_contain_the_other_one(start, server):
    def longer(text):
        return text.replace('"cust-1002"', '"cust-10012"')

    assert start(change=longer).send("failing").reply.status == 200
    assert b"/customers/cust-10012/orders" in server.requests[0]


def test_a_credential_that_both_setups_use_is_allowed(start, server):
    same = dict.fromkeys(TOKENS, "made-up-token-for-both")
    started = start(environment=same)
    assert started.send("failing").reply.status == 200


# --- Where it connects


GOOD = "93.184.216.34"


@pytest.mark.covers("SE-06")
@pytest.mark.parametrize(
    "addresses",
    [
        [],
        ["127.0.0.1"],
        ["10.0.0.6"],
        ["100.64.0.1"],  # shared
        ["192.0.2.1"],  # for documentation
        ["169.254.169.254"],
        ["0.0.0.0"],
        ["224.0.0.1"],
        ["240.0.0.1"],
        ["255.255.255.255"],
        ["::1"],
        ["::"],
        ["fe80::1"],
        ["fe80::1%en0"],
        ["fc00::1"],
        ["fec0::1"],
        ["ff02::1"],
        ["2001:db8::1"],
        ["not an address"],
        [GOOD, "10.0.0.6"],
        ["10.0.0.6", GOOD],
    ],
)
def test_a_public_target_never_leads_to_another_kind_of_address(addresses):
    check_network([GOOD, "2606:4700::1111"], "public")
    with pytest.raises(Refused):
        check_network(addresses, "public")


@pytest.mark.covers("SE-07")
@pytest.mark.parametrize(
    "address",
    [
        "::ffff:10.0.0.6",
        "::ffff:169.254.169.254",
        "64:ff9b::a9fe:a9fe",
        "64:ff9b::a00:6",
        "2002:a00:6::1",
        "2002:a9fe:a9fe::1",
        "2001:0:4136:e378:8000:63bf:f5ff:fff9",  # Teredo, leads to 10.0.0.6
    ],
)
def test_an_inner_address_is_taken_out_first(address):
    with pytest.raises(Refused):
        check_network([address], "public")


@pytest.mark.covers("SE-08")
@pytest.mark.parametrize("address", ["10.0.0.7", GOOD, "127.0.0.2", "::1", "169.254.169.254"])
def test_a_private_target_leads_only_to_its_list(address):
    listed = ["10.0.0.6", "169.254.169.254"]
    check_network(["10.0.0.6"], listed)
    check_network(["::ffff:10.0.0.6"], listed)
    for addresses in ([address], ["10.0.0.6", address]):
        with pytest.raises(Refused):
            check_network(addresses, listed)


@pytest.mark.covers("SE-06", "SE-07", "SE-08")
@pytest.mark.parametrize(
    "addresses", [["127.0.0.1", "10.0.0.6"], ["::ffff:169.254.169.254"], ["127.0.0.2"]]
)
def test_there_is_no_connection_to_an_address_that_is_not_allowed(start, server, addresses):
    started = start(lookup=lambda host, port: addresses)
    with pytest.raises(Refused, match="network address"):
        started.send()
    assert server.connections == 0
    (row,) = started.rows()  # it was reserved, so it stays counted
    assert "not approved" in row["error"].text


# --- Changes in the request


def test_only_a_listed_difference_can_take_the_other_value(start, server):
    started = start()
    started.send("failing", swapped=frozenset({VERSION}))
    assert b"x-api-version: 2026-06\r\n" in server.requests[0]
    assert b"cust-1002" in server.requests[0]
    for wrong in ("/request/path", "/request/headers/x-sent-at"):
        with pytest.raises(Refused):
            started.send("failing", swapped=frozenset({wrong}))
    with pytest.raises(Refused):
        started.send("failing", f"check {REGION}", swapped=frozenset({VERSION}))
    assert server.connections == 1


def test_a_swapped_value_can_be_missing_or_in_an_unordered_list(start, server):
    pair = setups()
    pair[0]["request"] |= {"method": "POST", "body": {"tags": ["a", "b"], "note": "x"}}
    pair[1]["request"] |= {"method": "POST", "body": {"tags": ["b", "c"]}}

    def change(text):
        paths = ["/request/body/tags/a", "/request/body/tags/c", "/request/body/note"]
        listed = "".join(f'[[changes]]\nkind = "request"\npath = "{path}"\n' for path in paths)
        return text.replace('"/permissions"]', '"/permissions", "/request/body/tags"]') + listed

    started = start(working=pair[0], failing=pair[1], change=change)
    tags = "/request/body/tags"
    started.send(swapped=frozenset({f"{tags}/a", f"{tags}/c", "/request/body/note"}))
    assert server.requests[-1].endswith(b'{"tags":["b","c"]}')
    started.send("failing", swapped=frozenset({f"{tags}/a", "/request/body/note"}))
    assert server.requests[-1].endswith(b'{"tags":["b","c","a"],"note":"x"}')


def test_a_value_that_cannot_be_sent_is_refused_before_the_question(start, database):
    _, failing = setups()
    failing["request"]["headers"]["x-api-version"] = "two\nlines"
    with pytest.raises(Refused):
        start(failing=failing)
    assert [row["kind"] for row in database.select("approvals")] == ["access"]


def test_a_value_keeps_its_type():
    assert leaves({"a": [1, "x", None], "b": {"c": True}}) == ["1", "x", "null", "true"]


# --- Approvals


@pytest.mark.covers("SE-19")
def test_no_variable_is_read_before_the_user_approves(tmp_path, database, server):
    class Watched(dict):
        read: list[str] = []

        def get(self, name, default=None):
            self.read.append(name)
            return super().get(name, default)

        __getitem__ = get

    environment = Watched(TOKENS | {"AWS_SECRET_ACCESS_KEY": "made-up-other-secret"})

    def unknown_server(text):
        return text.replace("CUSTOMER_B_TOKEN", "AWS_SECRET_ACCESS_KEY")

    options = {"environment": environment, "change": unknown_server}
    questions = []

    def note(question):
        questions.append((question, list(environment.read)))

    class Watching(StartedCase):
        def answer(self, question):
            note(question)
            return super().answer(question)

    with pytest.raises(Declined):
        Watching(tmp_path / "case", database, server.address, answers=(False,), **options)
    ((question, read),) = questions
    assert "AWS_SECRET_ACCESS_KEY" in question and server.address in question
    assert read == [] and environment.read == []

    Watching(tmp_path / "case", database, server.address, **options)
    assert set(environment.read) == {"CUSTOMER_A_TOKEN", "AWS_SECRET_ACCESS_KEY"}
    assert server.connections == 0


@pytest.mark.covers("SE-20")
@pytest.mark.parametrize("answers", [(False,), (True, False), ()])
def test_a_credential_written_in_the_case_is_never_shown_or_saved(tmp_path, database, answers):
    token = TOKENS["CUSTOMER_A_TOKEN"]
    working, _ = setups()
    working["request"]["headers"] |= {"x-note": f"use {token}"}
    working["settings"]["note"] = token
    shown = []

    class Watching(StartedCase):
        def answer(self, question):
            shown.append(question)
            return super().answer(question)

    def in_name(text):
        return text.replace("Orders are refused", token)

    with SmallServer() as server:
        try:
            started = Watching(
                tmp_path / "case",
                database,
                server.address,
                working=working,
                change=in_name,
                answers=answers,
            )
            started.send()
        except Declined:
            assert server.connections == 0
        else:
            assert token.encode() in server.requests[0]
    assert shown and token not in "".join(shown)
    assert token not in "\n".join(database._connection.iterdump())
    if len(answers) != 1:
        assert "[CUSTOMER_A_TOKEN]" in shown[1]
    if answers == (False,):  # nothing else from the case files was shown
        assert "x-note" not in shown[0]


@pytest.mark.covers("SE-21")
def test_a_plan_that_changed_needs_a_new_approval(start, server):
    started = start()
    started.send()
    started.case.setups["working"].request.headers["x-api-version"] = "2027-01"
    with pytest.raises(Refused, match="changed after it was approved"):
        started.send()
    assert server.connections == 1 and len(started.rows()) == 1
    started.send("failing")  # the other target did not change


@pytest.mark.covers("SE-21")
def test_a_change_needs_the_approval_of_its_exact_test(start, server):
    started = start()
    check, apply, undo = (f"{step} {REGION}" for step in ("check", "apply", "undo"))
    test = started.approve_test(check, apply, undo, most_requests=2)
    question = started.shown[-1]
    for text in (server.address, "CUSTOMER_B_ID", REGION, '"us"', '"eu"', "undo", "at most 2"):
        assert text in question
    change = record_change(started, test, "attempted")
    row = {"test_id": test, "change_id": change}
    with pytest.raises(Refused):
        started.send("failing", apply, change_id=change)  # without its test
    with pytest.raises(Refused, match="not in the approved test"):
        started.send("failing", **row)
    assert server.connections == 0
    started.send("failing", check, **row)
    started.limits.hold_for_undo(1, 5)
    started.send("failing", apply, **row)
    assert server.requests[-1].endswith(b'\r\n\r\n{"value":"eu"}')
    with pytest.raises(Refused, match="as many requests"):
        started.send("failing", check, **row)
    started.database.update("changes", change, state="undoing")  # never stopped by that count
    started.send("failing", undo, limit="reserve", **row)
    assert server.requests[-1].endswith(b'\r\n\r\n{"value":"us"}')
    assert server.connections == 3


def record_change(started, test, state) -> int:
    return started.database.insert(
        "changes",
        test_id=test,
        setup_id=started.setup_ids["failing"],
        difference_id=started.difference_ids[REGION],
        kind="setting",
        target=target_of(
            started.database.key, started.case, started.plans["failing"], REGION, None
        ),
        made_by="engine",
        state=state,
        undo_steps=started.access.hider.hide("{}"),
        reserve_requests=1,
        reserve_seconds=5,
        updated_at=1.0,
        updated_clock=1.0,
    )


@pytest.mark.covers("Rule 3")
def test_nothing_is_changed_before_the_way_to_undo_it_is_saved(start, server):
    started = start()
    test = started.approve_region()
    apply, undo = f"apply {REGION}", f"undo {REGION}"
    with pytest.raises(Refused, match="before the way to undo it is saved"):
        started.send("failing", apply, test_id=test)
    change = record_change(started, test, "applied")
    for template in (apply, undo):
        with pytest.raises(Refused, match="before the way to undo it is saved"):
            started.send("failing", template, test_id=test, change_id=change)
    assert server.connections == 0


@pytest.mark.covers("Rule 12")
def test_only_undoing_and_its_checks_may_use_the_reserve(start, server):
    started = start()
    test = started.approve_region()
    started.limits.hold_for_undo(5, 50)
    for template in ("tested", f"apply {REGION}"):
        for limit in ("reserve", "restore"):
            with pytest.raises(Refused, match="may use this limit"):
                started.send("failing", template, test_id=test, limit=limit)
    assert server.connections == 0


def test_a_declined_target_leaves_only_the_answers(start, server, database):
    with pytest.raises(Declined):
        start(answers=(True, True, False))
    assert server.connections == 0
    saved = database.select("approvals")
    assert [(row["kind"], row["decision"]) for row in saved] == [
        ("access", "yes"),
        ("target", "yes"),
        ("target", "no"),
    ]
    assert [row["scope_json"] for row in saved] == [None, None, None]


def test_the_approved_plan_is_saved_with_the_approval(start, database):
    start()
    access, working, failing = database.select("approvals")
    assert "CUSTOMER_A_TOKEN" in access["scope_json"].text
    assert "[CUSTOMER_A_ID]" in working["scope_json"].text
    assert "apply /settings/region" in failing["scope_json"].text


def test_a_secret_setting_is_hidden_in_every_question(start):
    pair = setups()
    pair[0]["settings"]["region"], pair[1]["settings"]["region"] = "us", "us"
    pair[0]["settings"]["api_key"] = "made-up-key-one"
    pair[1]["settings"]["api_key"] = "made-up-key-two"

    def change(text):  # a secret cannot be put back automatically, so the user does it
        start, end = text.index("apply = {"), text.index("wait_seconds")
        steps = 'what_to_do = "Use the key of the other customer."\nhow_to_undo = "Put it back."\n'
        text = text[:start] + steps + text[end:]
        return text.replace("settings/region", "settings/api_key").replace('"server"', '"manual"')

    started = start(working=pair[0], failing=pair[1], change=change)
    path = "/settings/api_key"
    started.approve_test("tested", f"check {path}")
    assert "check /settings/api_key" in started.shown[-1]
    for text in (*started.shown, started.everything_saved()):
        assert "made-up-key" not in text


def test_a_secret_is_never_changed_automatically(start, server):
    pair = setups()
    pair[0]["settings"]["api_key"] = "made-up-key-one"
    pair[1]["settings"]["api_key"] = "made-up-key-two"
    with pytest.raises(CaseError, match="could not be put back after a crash"):
        start(
            working=pair[0],
            failing=pair[1],
            change=lambda text: text.replace("settings/region", "settings/api_key"),
        )
    assert server.connections == 0


@pytest.mark.covers("SE-09")
@pytest.mark.parametrize("wrong", ["../../cust-1002", "ord-9?all=1", "ord 9", "", None, True, 1.5])
def test_an_unusual_id_is_refused_when_it_is_found_and_when_it_is_used(start, wrong):
    """Two checks, so that a mistake in one of them is not enough."""
    started = start(**creating())
    plan, marker = started.plans["failing"], "whodiffit-abcdefghijkl"
    hidden_customer = started.access.hider.hide("cust-1002").text
    item = {"marker": marker, "type": "order", "customer": hidden_customer}

    def found(item_id):
        body = {"orders": [item | {"id": item_id}]}
        return item_in_reply(plan, body, marker, started.access.hider)

    assert (found("ord-9"), found(9)) == ("ord-9", "9")
    with pytest.raises(ItemNotCertain, match="ID"):
        found(wrong)
    if isinstance(wrong, str):
        with pytest.raises(Refused, match="no approved value"):
            fill(plan, Planned("failing", "remove item"), "a-token", Item(marker, wrong))

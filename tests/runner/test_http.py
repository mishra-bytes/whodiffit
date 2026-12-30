"""How requests are sent: certificates, redirects, proxies, cookies, and limits on the reply."""

import ast
import gzip
import re
import signal
import time
from pathlib import Path

import pytest
from made_up_case import setups
from small_server import SmallServer, make_certificate, reply
from started_case import REGION, TOKENS, StartedCase

from practice_api.launcher import PracticeApi
from whodiffit.case import CaseError
from whodiffit.db import open_database
from whodiffit.limits import LimitReached, elapsed
from whodiffit.runner.guard import Declined
from whodiffit.runner.http import within

ROOT = Path(__file__).parents[2]
FAULT = ROOT / "practice_api/cases/development/case-001/fault.toml"
HOST = "shop.test"


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


@pytest.fixture
def start(tmp_path, database):
    def start_case(address: str, **options) -> StartedCase:
        return StartedCase(tmp_path / "case", database, address, **options)

    return start_case


# --- Rules 2 and 8

NETWORK_LIBRARIES = {
    "aiohttp", "asyncio", "ftplib", "http", "httpcore2", "httpx2", "requests", "smtplib", "socket",
    "subprocess", "urllib.request", "urllib3", "websockets", "xmlrpc",
}  # fmt: skip
OPENS_A_CONNECTION = re.compile(
    r"(create|open)_(unix_)?(connection|server|datagram_endpoint)|sock_connect|connect_(tcp|unix)"
    r"|start_(unix_)?server|subprocess_(exec|shell)"
)


@pytest.mark.covers("Rule 2")
def test_only_http_py_can_open_a_connection():
    """To the tested API. `agent/provider.py` may only reach the AI provider, at a fixed address."""
    allowed = {
        ("runner/guard.py", "httpx2.Request"),  # the type of a finished request
        ("agent/loop.py", "asyncio.Runner"),  # runs the tools inside this program
    }
    found = set()
    for file in (ROOT / "whodiffit").rglob("*.py"):
        path = file.relative_to(ROOT / "whodiffit").as_posix()
        for node in ast.walk(ast.parse(file.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [each.name for each in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                names = [f"{node.module}.{each.name}" for each in node.names]
            for name in names:
                if any(name == each or name.startswith(f"{each}.") for each in NETWORK_LIBRARIES):
                    found.add((path, name))
            called = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
            if OPENS_A_CONNECTION.fullmatch(called):  # also with a tool that is allowed
                found.add((path, called))
    assert {path for path, _ in found - allowed} == {"runner/http.py", "agent/provider.py"}


@pytest.mark.covers("Rule 2", "Rule 8")
def test_every_received_request_has_a_row_and_its_own_customer(tmp_path, start):
    with PracticeApi(FAULT, tmp_path / "log") as api:
        started = start(api.address)
        test = started.approve_region()
        for _ in range(3):
            assert started.send("working").reply.status == 200
            assert started.send("failing").reply.status == 403
        started.changes.hold("failing", [REGION])
        assert started.changes.make(test, "failing", REGION)
        assert started.changes.undo_all()
        received = api.requests()
    rows = started.rows()
    assert len(received) == len(rows) == 11
    for request, row in zip(received, rows, strict=True):
        assert row["sent_at"] <= request["at"]
        expected = started.access.hider.hide_path(request["path"]).text
        assert f'"path": "{expected}"' in row["request_json"].text
        assert f'"method": "{request["method"]}"' in row["request_json"].text
        for own, other in (("1001", "1002"), ("1002", "1001")):
            if f"cust-{own}" in request["path"]:
                assert f"made-up-token-for-{own}" in str(request)
                assert other not in str(request["path"]) + str(request["headers"][1:])
    for token in TOKENS.values():
        assert token not in started.everything_saved()


def test_the_bytes_on_the_network_are_exactly_the_shown_request(start):
    working, _ = setups()
    working["request"] |= {
        "method": "POST",
        "query": {"b": ["2", "1"], "a": "x y&z=\u00f6"},
        "body": {"text": "\u00f6 \u2028", "n": 1.50, "none": None},
    }
    with SmallServer() as server:
        start(server.address, working=working).send()
        (request,) = server.requests
    body = '{"text":"\u00f6 \u2028","n":1.5,"none":null}'.encode()
    head = (
        "POST /v1/customers/cust-1001/orders?b=2&b=1&a=x%20y%26z%3D%C3%B6 HTTP/1.1\r\n"
        f"host: 127.0.0.1:{server.port}\r\n"
        "accept: */*\r\n"
        "accept-encoding: identity\r\n"
        "authorization: Bearer made-up-token-for-1001\r\n"
        f"content-length: {len(body)}\r\n"
        "content-type: application/json\r\n"
        "user-agent: whodiffit\r\n"
        "x-api-version: 2026-06\r\n"
        "x-sent-at: 2026-01-01T10:00:00Z\r\n"
        "\r\n"
    )
    assert request == head.encode() + body


# --- Certificates


def private_target(file: str | None):
    """Both targets are on a host name with HTTPS, at an address of this computer."""

    def change(text: str) -> str:
        named = f'\ncertificate = "{file}"' if file else ""
        return text.replace('network = ["127.0.0.1"]', f'network = ["127.0.0.1"]{named}')

    return change


def this_computer(host, port):
    assert host == HOST
    return ["127.0.0.1"]


@pytest.fixture
def secure(tmp_path, start):
    """Starts a case for a server with its own certificate."""
    (tmp_path / "case").mkdir()

    def start_secure(server: SmallServer, trusted: Path | None, **options) -> StartedCase:
        if trusted:
            (tmp_path / "case" / "server.pem").write_bytes(trusted.read_bytes())
        return start(
            f"https://{HOST}:{server.port}",
            change=private_target("server.pem" if trusted else None),
            lookup=this_computer,
            **options,
        )

    return start_secure


@pytest.mark.covers("SE-10")
def test_a_private_certificate_is_trusted_only_after_approval(tmp_path, secure):
    certificate = make_certificate(tmp_path, HOST)
    with SmallServer(certificate=certificate) as server:
        with pytest.raises(Declined):
            secure(server, certificate, answers=(False,))
        assert server.connections == 0
        started = secure(server, certificate)
        question = started.shown[0]
        assert "organizationName=Made-up server" in question
        assert started.approvals.approved("access", "working")["certificate"]["sha256"] in question
        # The approved copy is used, and not whatever is in the file later.
        (tmp_path / "case" / "server.pem").write_text("something else")
        assert started.send().reply.status == 200
        assert len(server.requests) == 1


@pytest.mark.covers("SE-10", "SE-16")
def test_a_certificate_that_the_user_was_not_asked_about_is_not_trusted(tmp_path, secure):
    certificate = make_certificate(tmp_path, HOST)
    other = make_certificate(tmp_path, HOST, "other")
    with SmallServer(certificate=certificate) as server:
        for trusted in (None, other):
            sent = secure(server, trusted).send()
            assert sent.reply.status is None and not sent.reply.timed_out
        assert server.connections == 2
        assert server.requests == []


@pytest.mark.covers("SE-16")
@pytest.mark.parametrize(("host", "expired"), [("other.test", False), (HOST, True)])
def test_nothing_is_sent_to_a_server_with_an_invalid_certificate(tmp_path, secure, host, expired):
    certificate = make_certificate(tmp_path, host, expired=expired)
    with SmallServer(certificate=certificate) as server:
        started = secure(server, certificate)
        assert started.send().reply.status is None
        assert server.connections == 1
        assert server.requests == []
    assert "connection failed" in started.rows()[0]["error"].text


@pytest.mark.parametrize("content", [b"", b"not a certificate", b"\xff", b"two"])
def test_a_certificate_file_that_is_not_one_certificate_is_refused(tmp_path, secure, content):
    if content == b"two":
        content = b"".join(make_certificate(tmp_path, HOST, n).read_bytes() for n in ("a", "b"))
    file = tmp_path / "wrong.pem"
    file.write_bytes(content)
    with SmallServer() as server, pytest.raises(CaseError, match="exactly one certificate"):
        secure(server, file)


# --- What the library must not do


@pytest.mark.covers("SE-13")
@pytest.mark.parametrize("status", ["301 Moved", "302 Found", "307 Again", "308 Again"])
def test_a_redirect_is_not_followed(start, status):
    with SmallServer() as elsewhere:
        answer = reply(status=status, headers=f"Location: {elsewhere.address}/v1\r\n")
        with SmallServer(answer) as server:
            sent = start(server.address).send()
            assert sent.reply.status == int(status[:3])
            assert server.connections == 1
        assert elsewhere.connections == 0


@pytest.mark.covers("SE-14")
def test_a_proxy_in_the_environment_is_not_used(start, monkeypatch):
    with SmallServer() as proxy, SmallServer() as server:
        for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(name, proxy.address)
        monkeypatch.delenv("NO_PROXY", raising=False)
        assert start(server.address).send().reply.status == 200
        assert (server.connections, proxy.connections) == (1, 0)


@pytest.mark.covers("SE-15")
def test_a_cookie_is_not_sent_with_the_next_request(start):
    with SmallServer(reply(headers="Set-Cookie: visit=made-up-visit\r\n")) as server:
        started = start(server.address)
        for _ in range(2):
            started.send()
        assert server.connections == 2
    assert not any(b"cookie" in request.lower() for request in server.requests)
    assert server.requests[0] == server.requests[1]
    assert "made-up-visit" not in started.everything_saved()


# --- Limits on the reply

LIMIT = 5 * 1024 * 1024


@pytest.mark.covers("SE-17")
@pytest.mark.parametrize("size", [LIMIT + 1, 50 * 1024 * 1024])
def test_a_small_reply_that_unpacks_to_a_large_one_is_stopped(start, size):
    packed = gzip.compress(b'"' + b" " * (size - 2) + b'"')
    assert len(packed) < 60_000
    with SmallServer(reply(packed, headers="Content-Encoding: gzip\r\n")) as server:
        sent = start(server.address).send()
    assert sent.reply.is_incomplete and sent.reply.status is None and sent.reply.content is None


@pytest.mark.covers("SE-17")
def test_a_reply_at_the_limit_is_read_and_a_larger_one_is_not(start):
    def of_size(size):
        return reply(b'"' + b"x" * (size - 2) + b'"')

    head = len(of_size(1000)) - 1000 + 10
    with SmallServer(of_size(LIMIT - head), of_size(LIMIT + 1)) as server:
        started = start(server.address)
        assert started.send().reply.status == 200
        too_large = started.send()
    assert too_large.reply.is_incomplete
    assert started.rows()[1]["response_json"] is None
    assert "larger than 5 MB" in started.rows()[1]["error"].text


def slowly(data: bytes, seconds: float = 0.05):
    def parts():
        for place in range(len(data)):
            yield data[place : place + 1]
            time.sleep(seconds)

    return parts


@pytest.mark.covers("SE-18")
@pytest.mark.parametrize("slow_part", ["everything", "body"])
def test_a_reply_that_arrives_one_byte_at_a_time_is_stopped(start, slow_part):
    data = reply(b" " * 200)
    if slow_part == "body":
        head, _, body = data.partition(b"\r\n\r\n")

        def answer():
            yield head + b"\r\n\r\n"
            yield from slowly(body)()
    else:
        answer = slowly(data)
    with SmallServer(answer) as server:
        started = start(server.address, timeout=0.5)
        began = time.monotonic()
        sent = started.send()
        assert 0.4 < time.monotonic() - began < 2
    assert sent.reply.timed_out and sent.reply.status is None
    assert "in time" in started.rows()[0]["error"].text


@pytest.mark.covers("SE-18")
def test_ctrl_c_is_never_for_a_name_lookup():
    """One that hangs runs on, and would take Ctrl-C while the database holds it back."""
    blocked = within(elapsed() + 5, lambda: signal.pthread_sigmask(signal.SIG_BLOCK, ()))
    assert signal.SIGINT in blocked


def test_a_slow_name_lookup_counts_too(start):
    def slow(host, port):
        time.sleep(2)
        return ["127.0.0.1"]

    with SmallServer() as server:
        sent = start(server.address, timeout=0.3, lookup=slow).send()
        assert sent.reply.timed_out
        assert server.connections == 0


@pytest.mark.parametrize(
    "answer",
    [
        b"",
        b"not HTTP at all\r\n\r\n",
        reply(b"{}")[:-1],
        reply(b"x", headers="Content-Encoding: gzip\r\n"),
    ],
    ids=["nothing", "not HTTP", "cut off", "not packed"],
)
def test_a_broken_reply_is_not_a_result(start, answer):
    with SmallServer(answer) as server:
        started = start(server.address)
        assert started.send().reply.status is None
        assert server.connections == 1  # it is never sent a second time
    assert "connection failed" in started.rows()[0]["error"].text


@pytest.mark.parametrize(
    ("body", "saved"),
    [
        (b'{"a": 1, "a": 2}', '"body_is_json": false'),
        (b"[" * 100_000, '"body_is_json": false'),
        (b"\xff\xfe", '"body_is_json": false'),
        (b"null", '"body": null, "body_is_json": true'),
    ],
)
def test_an_unusual_body_is_kept_as_text(start, body, saved):
    with SmallServer(reply(body)) as server:
        assert saved in start(server.address).send().reply.content.text


def test_secrets_in_a_reply_are_not_saved(start):
    token, other = TOKENS.values()
    answer = reply(
        f'{{"echo": "{token}", "note": "for {other}", "password": "made-up-word"}}'.encode(),
        headers=f"X-Echo: Bearer {token}\r\nX-Two: 1\r\nX-Two: 2\r\n",
    )
    with SmallServer(answer) as server:
        started = start(server.address)
        text = started.send().reply.content.text
    assert '"x-two": ["1", "2"]' in text
    for saved in (text, started.everything_saved()):
        assert not any(secret in saved for secret in (token, other, "made-up-word"))


@pytest.mark.parametrize("body", [b"{}", b""])
def test_a_reply_after_the_computer_slept_is_too_late(start, computer_sleeps, body):
    def answer():
        computer_sleeps(3600)
        yield reply(body)

    with SmallServer(answer) as server:
        started = start(server.address)
        sent = started.send()
        assert sent.reply.timed_out and sent.reply.content is None
        with pytest.raises(LimitReached):
            started.send()
        assert server.connections == 1  # by now the time of the whole case is over

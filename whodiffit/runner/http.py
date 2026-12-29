"""The only file that sends requests to the tested API (docs/SECURITY.md sections 2 and 7)."""

import json
import logging
import socket
import ssl
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from queue import Empty, SimpleQueue
from signal import SIG_BLOCK, SIGINT, pthread_sigmask
from threading import Thread
from typing import Any

import httpcore2
import httpx2
from pydantic import JsonValue

from whodiffit.case import MEGABYTE, Role
from whodiffit.db import Database, Value
from whodiffit.limits import Limits, LimitUsed, elapsed
from whodiffit.redact import Hider, SecretFound, UnsafeValue
from whodiffit.runner.checks import HiddenReply
from whodiffit.runner.guard import (
    Access,
    Approvals,
    FinishedRequest,
    Item,
    OtherCustomer,
    Planned,
    Refused,
    check_finished,
    check_network,
    fill,
    item_in_reply,
    named,
    new_marker,
    other_customer,
    refuse_blocked,
    shown_request,
)

REPLY_LIMIT = 5 * MEGABYTE

# The library's log and error messages show the full address, with any secret in it.
for name in ("httpx2", "httpcore2"):
    logging.getLogger(name).setLevel(logging.CRITICAL + 1)  # also for the loggers below it

type Lookup = Callable[[str, int], list[str]]


class TooSlow(TimeoutError):
    """The whole reply did not arrive within the timeout."""


class TooLarge(Exception):
    """The reply is over the size limit."""


def look_up(host: str, port: int) -> list[str]:
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(entry[4][0] for entry in found))


@dataclass(frozen=True)
class Sent:
    """What came back. `request_id` is the row in `requests`."""

    request_id: int
    reply: HiddenReply


class Sender:
    """Sends requests of the approved plan, and nothing else."""

    def __init__(
        self,
        approvals: Approvals,
        current_plan: Callable[[Role], dict[str, Any]],
        access: Access,
        database: Database,
        limits: Limits,
        timeout: float,
        lookup: Lookup = look_up,
    ):
        self._approvals = approvals
        self._current_plan = current_plan
        self._credentials = access.credentials
        # Only for the tested request, while a setting is changed that is part of a credential.
        self.new_credential: str | None = None
        self._certificates = access.certificates
        self._hider = access.hider
        self._kept_apart = access.kept_apart
        self._database = database
        self._limits = limits
        self._timeout = timeout
        self._lookup = lookup
        self._sent_in_test: Counter[Value] = Counter()
        self._item_ids: dict[Value, str] = {}  # by change. Only `find item` adds one.

    def send(
        self,
        planned: Planned,
        *,
        timeout: float | None = None,
        limit: LimitUsed = "normal",
        **row: Value,
    ) -> Sent:
        """Reserve, check and send one attempt. `row` is saved with it in `requests`."""
        role = planned.role
        timeout = self._timeout if timeout is None else timeout
        self._approvals.check("target", role, self._current_plan(role))
        plans = {each: self._approvals.approved("target", each) for each in self._credentials}
        test, change = row.get("test_id"), row.get("change_id")
        if limit == "normal":
            refuse_blocked(self._database, plans.values(), test, change)
        elif not planned.template.startswith(MAY_USE_THE_RESERVE):
            raise Refused("Only undoing a change and checking it may use this limit.")
        if must_be_undone(plans[role], planned):
            is_undoing = planned.template.startswith(("undo ", "remove item"))
            state = "undoing" if is_undoing else "attempted"
            if change is None or not self._database.select("changes", id=change, state=state):
                raise Refused("Nothing is changed before the way to undo it is saved.")
            if not is_undoing:
                self._limits.check_undo_is_held()
        is_covered = self._approvals.covers(test) and limit != "restore"
        if is_covered or changes_data(plans[role], planned):
            approved = self.check_test(planned, test)
            if self._sent_in_test[test] >= approved["most_requests"] and limit == "normal":
                raise Refused("The test already sent as many requests as were approved.")
        item = self._item(change)
        if planned.template == "tested" and (plans[role]["disposable"] or {}).get("unique_name"):
            item = Item(new_marker())  # saved with the request, before it is sent
        credential = self._credentials[role]
        if planned.template == "tested" and self.new_credential is not None:
            credential = self.new_credential
        expected = fill(plans[role], planned, credential, item)
        foreign = other_customer(plans, self._credentials, role, self._kept_apart)
        check_finished(build(expected), expected, foreign)  # refused requests are not counted

        self._sent_in_test[test] += 1
        request_id = self._limits.reserve_request(
            timeout,
            limit=limit,
            request_json=shown_request(expected, self._hider),
            sent_at=time.time(),
            **row,
        )
        transport = GuardedTransport(
            expected,
            foreign,
            plans[role]["network"],
            self._certificates.get(role),
            self._lookup,
            deadline=elapsed() + timeout,
        )
        try:
            reply, problem = exchange(transport, expected, self._hider)
        except Refused as refused:
            self._database.update("requests", request_id, error=self._hider.hide(str(refused)))
            raise
        try:
            self._database.update(
                "requests",
                request_id,
                response_json=reply.content,
                error=None if problem is None else self._hider.hide(problem),
            )
        except SecretFound as found:  # the reply is thrown away, and only this fact is saved
            self._database.update("requests", request_id, error=self._hider.hide(str(found)))
            raise
        if planned.template == "find item" and reply.is_success():
            body = json.loads(reply.content.text)["body"]
            found_id = item_in_reply(plans[role], body, item.marker, self._hider)
            self._item_ids.pop(change, None)
            if found_id:
                self._item_ids[change] = found_id
        return Sent(request_id, reply)

    def check_test(self, planned: Planned, test_id: Any) -> dict[str, Any]:
        """The approved test, if this request is in it."""
        approved = self._approvals.approved("test", test_id)
        if named(planned) not in approved["requests"]:
            raise Refused("The request is not in the approved test.")
        return approved

    def found_item(self, change_id: int) -> bool:
        """Whether the last search found our item."""
        return change_id in self._item_ids

    def _item(self, change_id: Value) -> Item | None:
        """The names were saved before the request, and are read from there."""
        for change in self._database.select("changes", id=change_id):
            names = [change["marker"], change["operation"]]
            marker, operation = ("" if name is None else name.text for name in names)
            return Item(marker, self._item_ids.get(change_id), operation)
        return None


# These cannot make a change that has to be undone later.
MAY_USE_THE_RESERVE = ("undo ", "check ", "status ", "find item", "remove item")


def changes_data(plan: dict[str, Any], planned: Planned) -> bool:
    """Whether the user must approve the test it belongs to."""
    if plan["disposable"] is not None and planned.template in ("tested", "reset"):
        return True
    return must_be_undone(plan, planned)


def must_be_undone(plan: dict[str, Any], planned: Planned) -> bool:
    """Whether a saved record of the change must come first."""
    if planned.template == "tested":
        return plan["item"] is not None
    return planned.template.startswith(("apply ", "undo ", "remove item"))


def build(expected: FinishedRequest) -> httpx2.Request:
    host = f"[{expected.host}]" if ":" in expected.host else expected.host
    address = f"{expected.scheme}://{host}:{expected.port}"
    return httpx2.Request(
        expected.method,
        httpx2.URL(address).copy_with(raw_path=expected.path_and_query),
        headers=list(expected.headers),
        content=expected.body or None,
    )


def exchange(
    transport: GuardedTransport, expected: FinishedRequest, hider: Hider
) -> tuple[HiddenReply, str | None]:
    """Send once and read the reply within its limits. The library's own messages are dropped."""
    try:
        with transport:
            response = transport.handle_request(build(expected))
            try:
                body = bytearray()
                for part in response.iter_bytes():
                    body += part
                    if len(body) > REPLY_LIMIT:  # counted while it is unpacked
                        raise TooLarge
                    transport.check_deadline()
                transport.check_deadline()  # also if the computer slept while it waited
            finally:
                response.close()
            return hidden_reply(response, bytes(body), hider), None
    except TooSlow, httpx2.TimeoutException, httpcore2.TimeoutException:
        return HiddenReply(None, timed_out=True), "The reply did not arrive in time."
    except UnsafeValue:
        return HiddenReply(None, is_incomplete=True), "The reply cannot be hidden safely."
    except TooLarge:
        return HiddenReply(None, is_incomplete=True), "The reply is larger than 5 MB."
    except httpx2.TransportError, httpx2.DecodingError, httpcore2.NetworkError, OSError:
        return HiddenReply(None), "The connection failed, or the reply was not valid HTTP."


def hidden_reply(response: httpx2.Response, body: bytes, hider: Hider) -> HiddenReply:
    headers: dict[str, Any] = {}
    for name, value in response.headers.multi_items():
        known = headers.get(name)
        headers[name] = value if known is None else [*as_list(known), value]
    text = body.decode("utf-8", "backslashreplace")
    content: dict[str, JsonValue] = {
        "status": response.status_code,
        "headers": headers,
        "body": text,
        "body_is_json": False,
    }
    try:
        content |= {"body": json.loads(text, object_pairs_hook=once), "body_is_json": True}
    except ValueError, RecursionError:
        pass  # it stays a text
    try:
        return HiddenReply(response.status_code, hider.hide_json(content))
    except RecursionError:  # nested too deeply
        content |= {"body": text, "body_is_json": False}
        return HiddenReply(response.status_code, hider.hide_json(content))


def as_list(value: Any) -> list:
    return value if isinstance(value, list) else [value]


def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len(dict(pairs)) != len(pairs):
        raise ValueError("a name appears twice")
    return dict(pairs)


# --- The connection


class GuardedTransport(httpx2.HTTPTransport):
    """Checks the finished request as the last step, and connects only to an approved address.

    A new one is made for every request, so there are no cookies, no open connections and no
    sign-in state to share. There is no client around it, so nothing follows a redirect.
    """

    def __init__(
        self,
        expected: FinishedRequest,
        foreign: OtherCustomer,
        network: str | list[str],
        certificate: str | None,
        lookup: Lookup,
        deadline: float,
    ):
        if expected.scheme == "http":  # only this computer, so there is no certificate to check
            trusted = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        elif certificate is None:
            trusted = httpx2.create_ssl_context(trust_env=False)
        else:  # only this one, and not the usual ones as well
            trusted = ssl.create_default_context(cadata=certificate)
        super().__init__(verify=trusted, trust_env=False)
        self._pool.close()
        self._pool = httpcore2.ConnectionPool(
            ssl_context=trusted,
            network_backend=ApprovedNetwork(network, lookup, deadline),
            retries=0,
        )
        self._expected = expected
        self._foreign = foreign
        self._deadline = deadline

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        check_finished(request, self._expected, self._foreign)
        return super().handle_request(request)

    def check_deadline(self) -> None:
        if elapsed() > self._deadline:
            raise TooSlow


class ApprovedNetwork(httpcore2.NetworkBackend):
    def __init__(self, network: str | list[str], lookup: Lookup, deadline: float):
        self._network = network
        self._lookup = lookup
        self._deadline = deadline

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore2.NetworkStream:
        addresses = within(self._deadline, lambda: self._lookup(host, port))
        check_network(addresses, self._network)
        # The checked address is used, so the name is not looked up a second time.
        stream = httpcore2.SyncBackend().connect_tcp(
            addresses[0], port, time_left(self._deadline), None, socket_options
        )
        return LimitedStream(stream, self._deadline)

    def connect_unix_socket(self, *_: Any, **__: Any) -> httpcore2.NetworkStream:
        raise Refused("A local socket file is never an approved target.")


class LimitedStream(httpcore2.NetworkStream):
    """Stops a reply that is too slow or too large while it arrives, headers included."""

    def __init__(self, stream: httpcore2.NetworkStream, deadline: float):
        self._stream = stream
        self._deadline = deadline
        self._received = 0

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        # The library's own timeout is between two parts, and a server can send one byte at a time.
        data = self._stream.read(max_bytes, time_left(self._deadline))
        self._received += len(data)
        if self._received > REPLY_LIMIT:
            raise TooLarge
        return data

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._stream.write(buffer, time_left(self._deadline))

    def close(self) -> None:
        self._stream.close()

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore2.NetworkStream:
        secure = self._stream.start_tls(ssl_context, server_hostname, time_left(self._deadline))
        return LimitedStream(secure, self._deadline)

    def get_extra_info(self, info: str) -> Any:
        return self._stream.get_extra_info(info)


def time_left(deadline: float) -> float:
    left = deadline - elapsed()
    if left <= 0:
        raise TooSlow
    return left


def within[Answer](deadline: float, work: Callable[[], Answer]) -> Answer:
    """A name lookup has no timeout of its own, so it runs beside the program."""
    answers: SimpleQueue[tuple[bool, Any]] = SimpleQueue()

    def run() -> None:
        # Ctrl-C is only for the program itself, see `ctrl_c_waits` in db.py.
        pthread_sigmask(SIG_BLOCK, {SIGINT})
        try:
            answers.put((True, work()))
        except Exception as error:
            answers.put((False, error))

    Thread(target=run, daemon=True).start()
    try:
        worked, answer = answers.get(timeout=time_left(deadline))
    except Empty:
        raise TooSlow from None
    if not worked:
        raise answer
    return answer

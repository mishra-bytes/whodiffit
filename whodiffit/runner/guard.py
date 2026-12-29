"""Decides whether a request may be sent (docs/SECURITY.md sections 2 and 3).

The rule: a request is sent only if it is exactly what an approved template gives. Nothing here
judges an unknown field. Whatever is not in the template is refused.
"""

import base64
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import ssl
import string
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

from httpx2 import Request as BuiltRequest

from whodiffit.case import (
    MEGABYTE,
    ROLES,
    Case,
    CaseError,
    Request,
    RequestChange,
    Role,
    ServerChange,
    read_case_file,
)
from whodiffit.compare import (
    MISSING,
    Difference,
    Found,
    fields_of,
    find,
    item_name,
    items_to_hide,
    names_in,
    pointer,
    same,
)
from whodiffit.db import Database
from whodiffit.redact import (
    SHORTEST_CREDENTIAL,
    Hidden,
    Hider,
    Known,
    SecretFound,
    UnsafeValue,
    as_unicode,
    has_hidden_value,
    ways_to_write,
)

SHORT = 6  # the length from which a value can be searched for inside other text


class Refused(Exception):
    """The request must not be sent. The message is safe to show."""


# --- What may be sent


@dataclass(frozen=True)
class Planned:
    """Names one request of the approved plan. It holds no address and no value of its own."""

    role: Role
    # Or `find item`, `remove item`, or `check`, `apply` or `undo` and the path of the change.
    template: str = "tested"
    # Differences in the tested request that take the value of the other setup.
    swapped: frozenset[str] = frozenset()


@dataclass(frozen=True)
class FinishedRequest:
    """Every part of a request, exactly as it goes over the network."""

    method: str
    scheme: str
    host: str
    port: int
    path_and_query: bytes
    headers: tuple[tuple[str, str], ...]
    body: bytes = field(repr=False)


def plan_of(case: Case, differences: list[Difference], role: Role) -> dict[str, Any]:
    """Everything that may be sent to one target. This is what the user approves."""
    target = case.rules.targets[role]
    templates = {"tested": case.setups[role].request.model_dump(exclude_unset=True)}
    values = {}
    swaps = {}
    manual = {}
    new_credentials = []
    item = case.rules.created_item
    if item is not None:
        templates["find item"] = item.find.model_dump(exclude_unset=True)
        templates["remove item"] = item.cleanup.model_dump(exclude_unset=True)
        if item.status_check is not None:
            templates["status item"] = item.status_check.request.model_dump(exclude_unset=True)
    disposable = case.rules.disposable
    if disposable is not None and disposable.reset is not None:
        templates["reset"] = disposable.reset.request.model_dump(exclude_unset=True)
    by_path = {difference.path: difference for difference in differences}
    for change in case.rules.changes:
        difference = by_path.get(change.path)
        if difference is None:
            continue  # the setting is the same in both setups, so nothing needs to change
        both = {each: in_plan(getattr(difference, each)) for each in ROLES}
        if isinstance(change, RequestChange):
            swaps[change.path] = both
        elif change.setup == role:
            values[change.path] = both
            if change.new_credential:
                new_credentials.append(change.path)
            templates[f"check {change.path}"] = change.check.model_dump(exclude_unset=True)
            if change.status_check is not None:
                status = change.status_check.request.model_dump(exclude_unset=True)
                templates[f"status {change.path}"] = status
            if isinstance(change, ServerChange):
                templates[f"apply {change.path}"] = change.apply.model_dump(exclude_unset=True)
                templates[f"undo {change.path}"] = change.undo.model_dump(exclude_unset=True)
            else:
                manual[change.path] = {"do": change.what_to_do, "undo": change.how_to_undo}
    return {
        "setup": role,
        "address": target.address,
        "network": target.network,
        "customer": target.customer,
        "ignores_capitals": bool(target.ignores_capitals),
        "resources": target.resources,
        "sign_in": target.credential.model_dump(),  # `credential` would be hidden as a secret
        "certificate": target.certificate,
        "templates": templates,
        "values": values,
        "swaps": swaps,
        "manual": manual,
        "new_ones": new_credentials,  # a name with `credential` in it would be hidden as a secret
        "item": None if item is None else item.model_dump(exclude={"find", "cleanup"}),
        "disposable": None if disposable is None else disposable.model_dump(),
        "unordered": case.rules.unordered,
    }


def other_role(role: Role) -> Role:
    return "failing" if role == "working" else "working"


def in_plan(value: Found) -> dict[str, Any]:
    return {"missing": True} if value is MISSING else {"value": value}


def from_plan(saved: dict[str, Any]) -> Found:
    return saved.get("value", MISSING)


# --- Filling a template


SLOT = re.compile(r"\{(customer|value|marker|operation|id|resource:[^{}]+)\}")
MARKER = re.compile(r"whodiffit-[a-z]{12}")
ITEM_ID = re.compile(r"[A-Za-z0-9_-]+")
# A path as it is sent. A percent sign must start an encoded character.
PLAIN_PATH = re.compile(r"(?:[A-Za-z0-9._~!$&'()*+,;=:@/-]|%[0-9A-Fa-f]{2})+")
HEADER_NAME = re.compile(r"[a-z0-9!#$%&'*+.^_`|~-]+")
HEADER_VALUE = re.compile(r"(?:[\x21-\x7e](?:[\x20-\x7e\t]*[\x21-\x7e])?)?")
# These say how a message is sent. In a template they could hide a second request.
NOT_IN_A_TEMPLATE = {
    "host", "content-length", "transfer-encoding", "connection", "keep-alive", "upgrade", "te",
    "trailer", "expect", "proxy-authorization", "proxy-connection", "content-encoding",
}  # fmt: skip


@dataclass(frozen=True)
class Item:
    """The item that the tested request creates. `id` is known only after it was found."""

    marker: str = ""
    id: str | None = None
    operation: str = ""  # the name of one request, also of one that changes a setting


def new_marker() -> str:
    """The rule for a name that whodiffit makes up."""
    return f"whodiffit-{''.join(secrets.choice(string.ascii_lowercase) for _ in range(12))}"


EXAMPLE = Item(
    "whodiffit-abcdefghijkl", "ID-FROM-THE-API", "whodiffit-operationabc"
)  # shown when the user is asked


def fill(
    plan: dict[str, Any], planned: Planned, credential: str, item: Item | None = None
) -> FinishedRequest:
    """The exact request that an approved plan allows for these choices."""
    if planned.role != plan["setup"]:
        raise Refused("The request belongs to the other setup.")
    if planned.template not in plan["templates"]:
        raise Refused("The request is not in the approved plan.")
    template = plan["templates"][planned.template]
    if planned.swapped:
        if planned.template != "tested" or not planned.swapped <= plan["swaps"].keys():
            raise Refused("The request changes something that is not in the approved plan.")
        template = with_other_values(plan, template, planned.swapped)
        refuse_if_unnamed(plan, template)
    request = Request.model_validate(template)

    value: Found = MISSING
    kind, _, path = planned.template.partition(" ")
    if kind in ("apply", "undo"):  # there is no other choice: the value of the other setup, or ours
        setup = other_role(plan["setup"]) if kind == "apply" else plan["setup"]
        value = from_plan(plan["values"][path][setup])

    def slot(match: re.Match[str]) -> str:
        name = match[1]
        if name == "customer" and plan["customer"] is not None:
            return plan["customer"]
        if name.startswith("resource:") and name[9:] in plan["resources"]:
            return plan["resources"][name[9:]]
        if name == "value" and isinstance(value, str):
            return value
        if name == "marker" and item and MARKER.fullmatch(item.marker):
            return item.marker
        if name == "operation" and item and MARKER.fullmatch(item.operation):
            return item.operation
        if name == "id" and item and item.id and ITEM_ID.fullmatch(item.id):
            return item.id
        raise Refused(f"The slot {{{name.partition(':')[0]}}} in a request has no approved value.")

    def in_text(text: str) -> str:
        return SLOT.sub(slot, text)

    def in_address(text: str) -> str:
        return SLOT.sub(lambda match: quote(slot(match), safe=""), text)

    def in_body(part: Any) -> Any:
        if part == "{value}" and value is not MISSING:
            return value  # keeps its type, such as a number
        if isinstance(part, str):
            return in_text(part)
        if isinstance(part, list):
            return [in_body(item) for item in part]
        if isinstance(part, dict):
            return {in_text(name): in_body(item) for name, item in part.items()}
        return part

    if NOT_IN_A_TEMPLATE & request.headers.keys():
        raise Refused(
            "A request in the case names a header that whodiffit sets itself, or that says how the "
            "message is sent, such as Host or Content-Length. Leave it out."
        )
    headers = {name: in_text(text) for name, text in request.headers.items()}
    query = [
        (name, in_text(text))
        for name, texts in request.query.items()
        for text in ([texts] if isinstance(texts, str) else texts)
    ]
    sign_in = plan["sign_in"]
    text = sign_in_text(sign_in, credential)
    if sign_in["place"] == "header":
        headers[sign_in["field"].lower()] = text
    else:
        query.append((sign_in["field"], text))

    body = b""
    if request.has_body:
        body = json.dumps(in_body(request.body), ensure_ascii=False, separators=(",", ":")).encode()
        headers.setdefault("content-type", "application/json")
    path = in_address(request.path)
    if query:
        path += "?" + "&".join(f"{quote(n, safe='')}={quote(t, safe='')}" for n, t in query)
    address = urlsplit(plan["address"])
    port = address.port or (443 if address.scheme == "https" else 80)
    host_header = address.netloc
    if address.port == (443 if address.scheme == "https" else 80):
        host_header = address.netloc.rpartition(":")[0]
    return FinishedRequest(
        request.method,
        address.scheme,
        address.hostname or "",
        port,
        path.encode(),
        tuple(sorted({**headers, **added_headers(request, headers, host_header, body)}.items())),
        body,
    )


def added_headers(
    request: Request, headers: dict[str, str], host: str, body: bytes
) -> dict[str, str]:
    """The fixed list of headers that a template does not name."""
    added = {"host": host}
    for name, value in (
        ("accept", "*/*"),
        ("accept-encoding", "identity"),  # a reply that is not packed cannot unpack to a huge one
        ("user-agent", "whodiffit"),
    ):
        if name not in headers:
            added[name] = value
    if request.has_body or request.method in ("POST", "PUT", "PATCH"):
        added["content-length"] = str(len(body))
    return added


def sign_in_text(sign_in: dict[str, Any], credential: str) -> str:
    if sign_in["format"] == "Basic":
        both = f"{sign_in['user_name']}:{credential}"
        return "Basic " + base64.b64encode(both.encode()).decode()
    return sign_in["format"].replace("{credential}", credential)


def refuse_if_unnamed(plan: dict[str, Any], template: dict[str, Any]) -> None:
    """A change of the request must not remove the names by which it is found again."""
    text = json.dumps(template)
    has_marker = plan["item"] is not None or (plan["disposable"] or {}).get("unique_name")
    for name, is_needed in (
        ("{marker}", has_marker),
        ("{operation}", "status item" in plan["templates"]),
    ):
        if is_needed and name not in text:
            raise Refused(
                f"A change in case.toml would remove {name} from the tested request, so what the "
                "request leaves behind could not be found again. Put the name in the same place in "
                "both setups, or do not allow this change."
            )


def with_other_values(
    plan: dict[str, Any], template: dict[str, Any], swapped: frozenset[str]
) -> dict[str, Any]:
    """A copy of the tested request in which some differences take the other setup's value."""
    document = {"request": json.loads(json.dumps(template))}
    other = other_role(plan["setup"])
    for path in sorted(swapped):
        *parents, name = names_in(path)
        value = from_plan(plan["swaps"][path][other])
        parent = find(document, pointer(tuple(parents)))
        if isinstance(parent, dict) and value is MISSING:
            parent.pop(name, None)
        elif isinstance(parent, dict):
            parent[name] = value
        elif isinstance(parent, list) and pointer(tuple(parents)) in plan["unordered"]:
            parent[:] = [item for item in parent if item_name(item) != name]
            if value is not MISSING:
                copies = isinstance(value, list) and all(item_name(each) == name for each in value)
                parent.extend(value if copies and value else [value])
        elif isinstance(parent, list) and name.isdecimal() and int(name) < len(parent):
            parent[int(name)] = value
        else:
            raise Refused("A change does not fit the tested request.")
    return document["request"]


class ItemNotCertain(Refused):
    """The reply to a search does not show for certain which item is ours."""


def item_in_reply(plan: dict[str, Any], body: Any, marker: str, hider: Hider) -> str | bool:
    """The ID of our item in the reply to `find item`. False if there is none.

    The search must return our item and nothing else. Anything that is not certain is refused, so
    that the item of someone else is never removed (docs/SECURITY.md section 2.1).
    """
    places = plan["item"]

    def hidden(value: str, path: str) -> Any:
        return json.loads(hider.hide_json(value, names_in(path)).text)

    items = find(body, places["items_at"])
    if items == []:
        return False
    if not isinstance(items, list) or len(items) != 1:
        raise ItemNotCertain("The search for the created item did not give exactly one item.")
    wanted = {"marker": marker, "type": places["type"]}
    if places["customer_at"] is not None:
        wanted["customer"] = plan["customer"]
    for name, value in wanted.items():
        path = places[f"{name}_at"]
        if value is None or not same(find(items[0], path), hidden(value, path)):
            raise ItemNotCertain(f"The item that was found does not have our {name}.")
    found = find(items[0], places["id_at"])
    if isinstance(found, int) and not isinstance(found, bool):
        found = str(found)
    if not isinstance(found, str) or not ITEM_ID.fullmatch(found):
        raise ItemNotCertain("The ID of the created item cannot be used.")
    return found


# --- Recognising a target again (docs/SECURITY.md section 5.2)


def fingerprint(key: bytes, plan: dict[str, Any]) -> dict[str, Any]:
    """Three keyed hashes. They are the same in every case, and do not show the customer."""

    def keyed(*parts: str) -> str:
        return hmac.new(key, json.dumps(parts).encode(), "sha256").hexdigest()

    host = plain(urlsplit(plan["address"]).hostname or "").lower()
    if not host:
        raise Refused("The target cannot be recognised again, so it is not used.")
    if ":" in host:
        host = ipaddress.ip_address(host).compressed
    customer = plan["customer"] and plain(plan["customer"])
    return {
        "host": keyed(host),
        "as_written": customer and keyed(host, "as written", customer),
        "small": customer and keyed(host, "small", customer.lower()),
        "ignores_capitals": plan["ignores_capitals"],
    }


def plain(text: str) -> str:
    """The text without any encoding for a web address, also if it was encoded twice."""
    while (decoded := unquote(text)) != text:
        text = decoded
    return text


def is_same_target(first: dict[str, Any], second: dict[str, Any]) -> bool:
    if first["host"] != second["host"]:
        return False
    if first["as_written"] is None or second["as_written"] is None:
        return True  # the credential alone does not say which customer it is
    if first["as_written"] == second["as_written"]:
        return True
    ignores = first["ignores_capitals"] or second["ignores_capitals"]
    return first["small"] == second["small"] and ignores


class Blocked(Refused):
    """An unfinished change is still in place, or might be."""


def unfinished_changes(database: Database, plans: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every change of any case that blocks one of these targets."""
    ours = [fingerprint(database.key, plan) for plan in plans]
    return [
        change
        for change in database.select("changes")
        if change["state"] != "restored"
        and any(is_same_target(json.loads(change["target"]), each) for each in ours)
    ]


def refuse_blocked(
    database: Database,
    plans: Iterable[dict[str, Any]],
    test_id: Any = None,
    change_id: Any = None,
) -> None:
    """Only the running test may go on while something is changed, and only as it planned."""
    for change in unfinished_changes(database, plans):
        is_ours = test_id is not None and change["test_id"] == test_id
        is_being_made = change["id"] == change_id and change["state"] == "attempted"
        if not (is_ours and (change["state"] == "applied" or is_being_made)):
            (test,) = database.select("tests", id=change["test_id"])
            raise Blocked(
                "This target is blocked, because an earlier change was not confirmed as undone. "
                f"Run `whodiffit restore {test['case_id']}` to see what to put back."
            )


# --- Checking the finished request


@dataclass(frozen=True)
class OtherCustomer:
    """What must never be in a request to this customer. Also not the key of the AI provider."""

    anywhere: tuple[str, ...] = field(repr=False)
    # This customer's own values that contain one of those, such as cust-1001 and cust-100.
    own_and_longer: tuple[str, ...] = field(repr=False)
    whole_values: tuple[str, ...] = field(repr=False)  # too short to search for inside other text
    kept_apart: Hider = field(repr=False)


def other_customer(
    plans: dict[Role, dict[str, Any]], credentials: dict[Role, str], role: Role, kept_apart: Hider
) -> OtherCustomer:
    other = other_role(role)

    def values(of: Role) -> set[str]:
        plan = plans[of]
        return {credentials[of], *plan["resources"].values(), *filter(None, [plan["customer"]])}

    def forms(of: Role, some: set[str]) -> list[str]:
        user_name = plans[of]["sign_in"]["user_name"]
        long = [value for value in some if len(value) >= SHORT]
        return [form for value in long for form in ways_to_write(Known(value, user_name=user_name))]

    foreign = values(other) - values(role)  # what both list as their own is allowed
    anywhere = forms(other, foreign)
    longer = [own for own in forms(role, values(role)) if any(form in own for form in anywhere)]
    whole = {form for value in foreign if len(value) < SHORT for form in as_unicode(value)}
    return OtherCustomer(
        tuple(anywhere),
        tuple(sorted(longer, key=len)[::-1]),
        tuple(whole - values(role)),
        kept_apart,
    )


def check_finished(
    request: BuiltRequest, expected: FinishedRequest, foreign: OtherCustomer
) -> None:
    """The last step before the network. The order is the one in SECURITY.md section 2.2."""
    url = request.url
    scheme, host = url.raw_scheme.decode("ascii"), url.raw_host.decode("ascii").strip("[]")
    port = url.port or (443 if scheme == "https" else 80)
    if (scheme, host, port) != (expected.scheme, expected.host, expected.port):
        raise Refused("The address is not the approved one.")
    headers = [
        (name.decode("latin-1").lower(), value.decode("latin-1"))
        for name, value in request.headers.raw
    ]
    if [value for name, value in headers if name == "host"] != [dict(expected.headers)["host"]]:
        raise Refused("The Host header is not the approved host.")

    path, _, query = url.raw_path.partition(b"?")
    check_no_tricks(url.userinfo, path.decode("latin-1"), headers)

    body = request.content
    finished = (request.method, url.raw_path, tuple(sorted(headers)), body)
    if finished != (expected.method, expected.path_and_query, expected.headers, expected.body):
        raise Refused("The request is not exactly what the approved template gives.")
    refuse_provider_key(expected, foreign.kept_apart)
    document = json_without_repeats(body) if body else None

    texts = [url.raw_path.decode("latin-1"), unquote(url.raw_path.decode("latin-1"))]
    texts += [part for header in headers for part in header]
    texts.append(body.decode("utf-8"))
    for own in foreign.own_and_longer:
        texts = [text.replace(own, " ") for text in texts]
    if any(form in text for form in foreign.anywhere for text in texts):
        raise Refused("The request contains a credential or ID of the other customer.")
    whole = {unquote(part) for part in re.split(r"[/?&=]", url.raw_path.decode("latin-1"))}
    whole |= {value for _, value in headers} | set(leaves(document))
    if whole & set(foreign.whole_values):
        raise Refused("The request contains an ID of the other customer.")


def refuse_provider_key(request: FinishedRequest, kept_apart: Hider) -> None:
    """`kept_apart` knows only this key, in every way to write it."""
    parts = [part for header in request.headers for part in header]
    parts += [request.path_and_query.decode("latin-1"), request.body.decode("utf-8")]
    if holds(kept_apart, *parts):
        raise Refused(
            "A request of this case has the key of the AI provider in it. That key must never go "
            "to another API. Remove it from the case, and make a new key at the provider."
        )


def holds(kept_apart: Hider, *texts: str) -> bool:
    try:
        for text in texts:
            kept_apart.second_check(text)
    except SecretFound:
        return True
    return False


def check_no_tricks(userinfo: bytes, path: str, headers: list[tuple[str, str]]) -> None:
    if userinfo:
        raise Refused("The address contains a user name.")
    if not path.startswith("/") or not PLAIN_PATH.fullmatch(path):
        raise Refused("The path contains a character that is not allowed.")
    if re.search(r"%(2e|2f|5c|00)", path, re.IGNORECASE):
        raise Refused("The path contains an encoded dot, slash or backslash.")
    if any(part in (".", "..") for part in path.split("/")) or "//" in path:
        raise Refused("The path contains `.`, `..` or an empty part.")
    for name, value in headers:
        if not HEADER_NAME.fullmatch(name) or not HEADER_VALUE.fullmatch(value):
            raise Refused("A header contains a character that is not allowed.")
    names = [name for name, _ in headers]
    if len(set(names)) != len(names):
        raise Refused("A header appears twice.")


def json_without_repeats(body: bytes) -> Any:
    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        if len(dict(pairs)) != len(pairs):
            raise Refused("A name appears twice in the JSON body.")
        return dict(pairs)

    try:
        return json.loads(body, object_pairs_hook=once)
    except ValueError, RecursionError:
        raise Refused("The body is not valid JSON.") from None


def leaves(document: Any) -> list[str]:
    """Every value in a JSON document, as text."""
    if isinstance(document, dict):
        return [text for item in document.values() for text in leaves(item)]
    if isinstance(document, list):
        return [text for item in document for text in leaves(item)]
    return [document if isinstance(document, str) else json.dumps(document)]


# --- Checking where it connects (docs/SECURITY.md section 2.3)


NAT64 = ipaddress.ip_network("64:ff9b::/96")
type IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address


def inner_address(address: IPAddress) -> IPAddress:
    """Some IPv6 addresses carry the IPv4 address that they really lead to."""
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return address.ipv4_mapped
        if address in NAT64:
            return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if address.sixtofour:
            return address.sixtofour
        if address.teredo:
            return address.teredo[1]
    return address


def check_network(addresses: list[str], network: str | list[str]) -> None:
    """Every address that a host name leads to must be allowed."""
    if not addresses:
        raise Refused("The approved host has no network address.")
    for text in addresses:
        try:
            address = inner_address(ipaddress.ip_address(text))
        except ValueError:
            raise Refused("The approved host leads to an address that is not valid.") from None
        never = (
            address.is_link_local
            or address.is_multicast
            or address.is_unspecified
            or (address.is_reserved and not address.is_loopback)
        )
        if network == "public":
            # Python calls the old private range fec0::/10 public.
            allowed = address.is_global and not getattr(address, "is_site_local", False)
        else:
            allowed = address in {inner_address(ipaddress.ip_address(each)) for each in network}
        if never or not allowed:
            raise Refused("The approved host leads to a network address that is not approved.")


# --- Approvals (docs/SECURITY.md section 3)


type Ask = Callable[[str], bool]  # shows a text, and returns True only if the user typed `yes`
# Shows a text, and returns what the user typed without showing it. Empty if the seconds are over.
type AskSecret = Callable[[str, float | None], str]
type ApprovalKind = Literal["access", "target", "ai_data", "test", "restore"]


class Declined(Exception):
    """The user did not approve. Nothing is sent."""


class Approvals:
    """What the user approved in this run. Nothing is remembered for the next one."""

    def __init__(self, database: Database, case_id: int, ask: Ask):
        self._database = database
        self._case_id = case_id
        self._ask = ask
        self._approved: dict[tuple[ApprovalKind, Role | int], str] = {}
        self._rows: list[int] = []  # only of this run, and not of an earlier one of the same case

    def request(
        self,
        kind: ApprovalKind,
        exact: dict[Role | int, Any],
        text: str,
        scope: Hidden | None = None,
        test_id: int | None = None,
    ) -> int:
        """Ask once about these exact things, and save the decision. Returns its row."""
        yes = self._ask(text)
        # If one of these is refused, the case does not start, so nothing about it is kept.
        if not yes and kind not in ("test", "ai_data"):
            scope = None
            self.forget()
        row = self._database.insert(
            "approvals",
            case_id=self._case_id,
            test_id=test_id,
            kind=kind,
            scope_json=scope,
            decision="yes" if yes else "no",
            decided_at=time.time(),
        )
        self._rows.append(row)
        if not yes:
            raise Declined("You did not approve this, so nothing was sent.")
        if kind == "restore":
            kind = "target"  # the same check before each request, with a plan that only reads
        for subject, each in exact.items():
            self._approved[kind, subject] = json.dumps(each)  # the order counts too
        return row

    def forget(self) -> None:
        """Keep only that something was approved, and not what."""
        for row in self._rows:
            self._database.update("approvals", row, scope_json=None)

    def check(self, kind: ApprovalKind, subject: Role | int, exact: Any) -> None:
        """Just before each use, compare what is about to happen with what was approved."""
        if self._approved.get((kind, subject)) != json.dumps(exact):
            raise Refused("This was not approved, or it changed after it was approved.")

    def covers(self, test_id: Any) -> bool:
        return ("test", test_id) in self._approved

    def approved(self, kind: ApprovalKind, subject: Role | int) -> Any:
        if (kind, subject) not in self._approved:
            raise Refused("This was not approved.")
        return json.loads(self._approved[kind, subject])


def access_of(case: Case) -> dict[Role, dict[str, Any]]:
    """All that may be shown before the credentials are known, with the certificates."""
    access = {}
    for role in ROLES:
        target = case.rules.targets[role]
        certificate = None
        if target.certificate is not None:
            content = read_case_file(case.folder, target.certificate, MEGABYTE)
            certificate = describe_certificate(content)
        access[role] = {
            "address": target.address,
            "network": target.network,
            "credential_name": target.credential.name,
            "certificate": certificate,
        }
    return access


def describe_certificate(content: bytes) -> dict[str, str]:
    """Who a private certificate belongs to, and the text that will be trusted."""
    unusable = CaseError(
        "The file named in `certificate` must hold exactly one certificate as PEM text, and it "
        "must be one that can sign certificates, such as a self-signed one."
    )
    try:
        text = content.decode("ascii")
        fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(text)).hexdigest()
        trusted = ssl.create_default_context(cadata=text)
        (details,) = trusted.get_ca_certs()
    except ValueError, ssl.SSLError:
        raise unusable from None
    owner = ", ".join(f"{name}={value}" for part in details["subject"] for name, value in part)
    return {"owner": owner, "ends": details["notAfter"], "sha256": fingerprint, "text": text}


@dataclass(frozen=True)
class Access:
    """What may be used once the user approved the first question."""

    credentials: dict[Role, str] = field(repr=False)
    certificates: dict[Role, str] = field(repr=False)  # the approved copies, as PEM text
    hider: Hider = field(repr=False)
    kept_apart: Hider = field(repr=False)  # knows only the key of the AI provider


# The environment variable with the key of the AI provider, and the key if there is one.
type KeptApart = Mapping[str, str | None]
NOTHING_ELSE: KeptApart = {}


def no_secret(question: str, seconds: float | None = None) -> str:
    """The answer if there is no person at the terminal."""
    return ""


def is_sendable(credential: str) -> bool:
    return bool(credential and HEADER_VALUE.fullmatch(credential))


def open_access(
    case: Case,
    database: Database,
    approvals: Approvals,
    environment: Mapping[str, str],
    ask_secret: AskSecret = no_secret,
    kept_apart: KeptApart = NOTHING_ELSE,
) -> Access:
    """The first question. It comes before any credential is read, and sends nothing."""
    access = access_of(case)
    for name in kept_apart.keys() & {each["credential_name"] for each in access.values()}:
        raise CaseError(
            f"{name} is the key of the AI provider, so it must never go to another API. Use "
            "another environment variable for the credential of this case."
        )
    lines = ["This case wants to use these addresses and credentials. Nothing is sent yet."]
    for role, each in access.items():
        network = each["network"]
        lines += [
            "",
            f"{role} setup",
            f"  address:     {each['address']}",
            f"  network:     {network if network == 'public' else ', '.join(network)}",
            f"  credential:  the environment variable {each['credential_name']}",
        ]
        if each["certificate"]:
            lines += [
                f"  certificate: {json.dumps(each['certificate']['owner'])}",
                f"               ends {each['certificate']['ends']}",
                f"               SHA-256 {each['certificate']['sha256']}",
            ]
    row = approvals.request("access", dict(access), "\n".join(lines))

    credentials: dict[Role, str] = {}
    for role in ROLES:
        name = approvals.approved("access", role)["credential_name"]
        value = environment.get(name) or ask_secret(
            f"The environment variable {name} is not set. Type this credential of the {role} "
            "setup now, or leave it empty to stop. It is kept only until whodiffit ends."
        )
        if not value:
            raise CaseError(f"The environment variable {name} is not set.")
        if not is_sendable(value):
            raise CaseError(f"The credential {name} has a character that cannot be sent.")
        credentials[role] = value
    keys = [
        Known(key, is_credential=True)
        for value in kept_apart.values()
        # A file with settings can leave a line end or quotation marks around it.
        if len(key := (value or "").strip(string.whitespace + "\"'")) >= SHORTEST_CREDENTIAL
    ]
    only_keys = Hider(keys)
    user_names = [target.credential.user_name or "" for target in case.rules.targets.values()]
    if holds(only_keys, *credentials.values(), *user_names):
        raise CaseError(
            f"A credential of this case is the same as {' or '.join(kept_apart)}, the key of the "
            "AI provider, or has it inside. That key must never go to another API, so use another "
            "credential."
        )
    hider = Hider(case.known_values(credentials))
    for known in keys:
        hider.add(known)
    for known in items_to_hide(case, hider):
        hider.add(known)
    database.hider = hider
    database.update(
        "approvals", row, scope_json=hider.hide_json(access)
    )  # could not be checked before
    certificates = {
        role: each["certificate"]["text"] for role, each in access.items() if each["certificate"]
    }
    return Access(credentials, certificates, hider, only_keys)


def check_plans(plans: dict[Role, dict[str, Any]], access: Access) -> None:
    """Refuse a case that could not be carried out as it is described."""
    for role, plan in plans.items():
        check_plan(plan, access.credentials[role], access.kept_apart)
        refuse_secret_values(plan, access.hider)


def approve_targets(
    plans: dict[Role, dict[str, Any]], access: Access, approvals: Approvals
) -> None:
    """The second question, for each target: every request that may ever be sent to it."""
    hider = access.hider
    check_plans(plans, access)
    for role, plan in plans.items():
        shown = json.loads(hider.hide_json(plan).text)
        if shown.keys() != plan.keys():
            raise UnsafeValue(
                "An ID or a value in `hidden_values` is also a word that whodiffit itself writes, "
                "so its records would be unreadable. Use a different test value."
            )
        lines = [
            f"The {role} setup. These are all the requests that this case may send to it.",
            *where(shown),
            f"  resources: {json.dumps(shown['resources'])}",
        ]
        for template in plan["templates"]:
            planned = Planned(role, template)
            lines += described(plan, planned, access)
        for path in plan["swaps"]:
            lines += [
                "",
                f"  The tested request may also use, at {json.dumps(hider.hide(path).text)}:",
                f"    {value_text(plan, path, other_role(role), hider)}",
            ]
        for path, steps in plan["manual"].items():
            lines += manual_steps(path, steps, hider)
        for path in plan["new_ones"]:
            lines += new_credential_note(path, hider)
        lines += example_note(plan)
        if plan["disposable"]:
            lines += [
                "",
                "  The tested request may leave anything behind here. case.toml says that this is",
                f"  safe, because: {json.dumps(shown['disposable']['why_safe'])}",
            ]
        lines += ["", "Is this a test target, and may whodiffit send these requests to it?"]
        approvals.request("target", {role: plan}, "\n".join(lines), saved_plan(plan, hider))


def templates_of(plan: dict[str, Any], hider: Hider) -> str:
    """Every request of a plan with its slots, to see whether each field is marked rightly."""
    shown, sign_in = json.loads(hider.hide_json(plan).text), plan["sign_in"]
    lines = [
        f"The {plan['setup']} setup",
        *where(shown),
        f"  sign-in:   {sign_in['name']}, in the {sign_in['place']} {sign_in['field']}",
    ]
    for name, template in shown["templates"].items():
        lines += ["", f"  {json.dumps(name)}"]
        lines += [f"    {part}: {json.dumps(value)}" for part, value in template.items()]
    return "\n".join(lines)


def example_note(plan: dict[str, Any]) -> list[str]:
    """Which parts of the shown requests are only examples."""
    text = json.dumps(plan["templates"])
    names = {"{marker}": EXAMPLE.marker, "{operation}": EXAMPLE.operation}
    shown = [example for slot, example in names.items() if slot in text]
    if not shown:
        return []
    note = f"  Instead of {' and '.join(shown)}, each request gets its own 12 random letters."
    if plan["item"] is not None:
        note += f" Instead of {EXAMPLE.id}, it gets the ID of the item that was found with them."
    return ["", note]


def manual_steps(path: str, steps: dict[str, str], hider: Hider) -> list[str]:
    return [
        "",
        f"  You will be asked to change {json.dumps(hider.hide(path).text)} yourself:",
        f"    to make it: {json.dumps(hider.hide(steps['do']).text)}",
        f"    to undo it: {json.dumps(hider.hide(steps['undo']).text)}",
    ]


def new_credential_note(path: str, hider: Hider) -> list[str]:
    return [
        "",
        f"  After {json.dumps(hider.hide(path).text)} is changed, you will be asked for a new",
        "  credential of this setup. It is used only for the tested request, and never saved.",
    ]


def approve_test(
    plan: dict[str, Any],
    access: Access,
    approvals: Approvals,
    test_id: int,
    requests: list[Planned],
    most_requests: int,
) -> None:
    """Asked before every test that may change data. It covers this one test, with its undo."""
    hider = access.hider
    shown = json.loads(hider.hide_json(plan).text)
    role: Role = plan["setup"]
    lines = [f"A test in the {role} setup that changes data.", *where(shown)]
    paths = [each.template.partition(" ")[2] for each in requests if " /" in each.template]
    paths += [path for each in requests for path in sorted(each.swapped)]
    for path in filter(None, dict.fromkeys(paths)):
        lines += [
            "",
            f"  change:    {json.dumps(hider.hide(path).text)}",
            f"    from:    {value_text(plan, path, role, hider)}",
            f"    to:      {value_text(plan, path, other_role(role), hider)}",
        ]
        if path in plan["manual"]:
            lines += manual_steps(path, plan["manual"][path], hider)
        if path in plan["new_ones"]:
            lines += new_credential_note(path, hider)
    lines += ["", "These are its requests. A request named `undo` puts the old value back."]
    for planned in requests:
        lines += described(plan, planned, access)
    lines += example_note(plan)
    lines += ["", f"It sends at most {most_requests} requests. May whodiffit run this test?"]
    exact = {"requests": [named(each) for each in requests], "most_requests": most_requests}
    text = "\n".join(lines)
    approvals.request("test", {test_id: exact}, text, hider.hide_json(exact), test_id)


def approve_restore(
    plans: dict[Role, dict[str, Any]],
    access: Access,
    approvals: Approvals,
    requests: list[Planned],
) -> dict[Role, dict[str, Any]]:
    """Asked each time `whodiffit restore` checks. The returned plans can only read."""
    lines = ["To check what is still changed, these requests are sent once. They change nothing."]
    only_reading = {}
    for role, plan in plans.items():
        names = {each.template for each in requests if each.role == role}
        templates = {name: plan["templates"][name] for name in plan["templates"] if name in names}
        only_reading[role] = plan | {"templates": templates, "swaps": {}}
        if templates:
            shown = json.loads(access.hider.hide_json(plan).text)
            lines += ["", f"The {role} setup", *where(shown)]
    for planned in requests:
        lines += described(only_reading[planned.role], planned, access)
    shown = [each for each in (EXAMPLE.marker, EXAMPLE.operation) if each in "\n".join(lines)]
    if shown:
        note = f"  Instead of {' and '.join(shown)}, each request gets the name that was saved with"
        lines += ["", f"{note} its change."]
    lines += ["", "May whodiffit send them?"]
    scope = access.hider.hide_json({"requests": [named(each) for each in requests]})
    approvals.request("restore", dict(only_reading), "\n".join(lines), scope)
    return only_reading


def named(planned: Planned) -> dict[str, Any]:
    """A planned request, as it is saved with an approval."""
    return {
        "setup": planned.role,
        "template": planned.template,
        "swapped": sorted(planned.swapped),
    }


def where(shown: dict[str, Any]) -> list[str]:
    network = shown["network"]
    return [
        f"  address:   {shown['address']}",
        f"  network:   {network if network == 'public' else ', '.join(network)}",
        f"  customer:  {json.dumps(shown['customer'] or 'not named in the requests')}",
    ]


def value_text(plan: dict[str, Any], path: str, role: Role, hider: Hider) -> str:
    value = (plan["values"] | plan["swaps"])[path][role]
    if "value" not in value:
        return "nothing (it is left out)"
    return hider.hide_json(value["value"], fields_of(path, plan["unordered"])).text


def saved_plan(plan: dict[str, Any], hider: Hider) -> Hidden:
    """The plan with its secrets hidden. A value stands next to its path there, not in its field."""

    def hidden(paths: Iterable[str]) -> dict[str, Hidden]:
        return {
            path: Hidden(json.dumps({role: value_text(plan, path, role, hider) for role in ROLES}))
            for path in paths
        }

    changes = {name: hidden(plan[name]) for name in ("values", "swaps")}
    return hider.hide_json(plan | changes)


def described(plan: dict[str, Any], planned: Planned, access: Access) -> list[str]:
    """One request as it will really be sent, with its secrets hidden."""
    finished = fill(plan, planned, access.credentials[plan["setup"]], EXAMPLE)
    note = " (changed)" if planned.swapped else ""
    request = json.loads(shown_request(finished, access.hider).text)
    return [
        "",
        f"  {json.dumps(access.hider.hide(planned.template).text)}{note}",
        *(f"    {name}: {json.dumps(part)}" for name, part in request.items() if part != {}),
    ]


def refuse_secret_values(plan: dict[str, Any], hider: Hider) -> None:
    """After a crash, only saved data is left, and a secret is never saved."""
    for path, values in plan["values"].items():
        fields = fields_of(path, plan["unordered"])
        shown = hider.hide_json(values[plan["setup"]].get("value"), fields).text
        if f"undo {path}" in plan["templates"] and has_hidden_value(shown):
            raise CaseError(
                "A change on the server would replace a value that is hidden as a secret, so it "
                "could not be put back after a crash. Make it a manual change in case.toml."
            )


def check_plan(plan: dict[str, Any], credential: str, kept_apart: Hider) -> None:
    """Try every request of a plan before the user is asked, without sending anything."""
    swaps = [frozenset({path}) for path in plan["swaps"]] + [frozenset(plan["swaps"])]
    all_requests = [Planned(plan["setup"], template) for template in plan["templates"]]
    all_requests += [Planned(plan["setup"], swapped=each) for each in swaps]
    for planned in all_requests:
        finished = fill(plan, planned, credential, EXAMPLE)
        refuse_provider_key(finished, kept_apart)
        path = finished.path_and_query.decode("latin-1").partition("?")[0]
        check_no_tricks(b"", path, list(finished.headers))


def shown_request(finished: FinishedRequest, hider: Hider) -> Hidden:
    """A request as it is shown and saved: complete, with its secrets hidden."""
    return hider.hide_json(request_parts(finished, hider))


def request_parts(finished: FinishedRequest, hider: Hider) -> dict[str, Any]:
    """Not hidden yet, except for the path, which needs its own rule for short IDs."""
    path, _, query = finished.path_and_query.decode("ascii").partition("?")
    values: dict[str, list[str]] = {}
    for part in query.split("&") if query else []:
        name, _, text = part.partition("=")
        values.setdefault(unquote(name), []).append(unquote(text))
    parts = {
        "method": finished.method,
        "address": f"{finished.scheme}://{dict(finished.headers)['host']}",
        "path": hider.hide_path(path),
        "query": values,
        "headers": dict(finished.headers),
    }
    if finished.body:
        parts["body"] = json.loads(finished.body)
    return parts

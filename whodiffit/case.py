"""Loads and checks a case folder (docs/ARCHITECTURE.md section 6).

A case can come from someone else and can hold a secret by mistake. So a message from here never
contains a value from the files, only where the problem is.
"""

import ipaddress
import json
import os
import re
import stat
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from whodiffit.limits import LimitValues
from whodiffit.redact import Known, values_in_secret_fields

MEGABYTE = 1024 * 1024
SETUP_FILE_LIMIT = 1 * MEGABYTE
EVIDENCE_FILE_LIMIT = 20 * MEGABYTE
ALL_EVIDENCE_LIMIT = 100 * MEGABYTE
EVIDENCE_ENDINGS = (".log", ".txt", ".md", ".json")

type Role = Literal["working", "failing"]
ROLES: tuple[Role, Role] = ("working", "failing")


class CaseError(Exception):
    """The case cannot be used. The message is safe to show and says what to change."""


# --- Reading files (docs/SECURITY.md section 7)


def shown(name: str) -> str:
    """A file name that is safe to show."""
    if re.fullmatch(r"[\w. /-]{1,200}", name, re.ASCII):
        return name
    return "a file with unusual characters in its name"


def read_case_file(folder: Path, name: str, limit: int) -> bytes:
    """Read one ordinary file inside the case folder. A link at any step is refused."""
    *folders, last = name.split("/")
    if any(part in ("", ".", "..") for part in [*folders, last]):
        raise CaseError(f"{shown(name)}: the path is not allowed.")
    only_folders = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
    opened = os.open(folder, only_folders)
    try:
        for part in folders:
            inner = os.open(part, only_folders | os.O_NOFOLLOW, dir_fd=opened)
            os.close(opened)
            opened = inner
        # Without O_NONBLOCK, opening a pipe would wait for ever.
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with open(os.open(last, flags, dir_fd=opened), "rb") as file:
            # Checked on the open file, so it cannot be swapped after the check.
            details = os.fstat(file.fileno())
            if not stat.S_ISREG(details.st_mode):
                raise CaseError(f"{shown(name)} is not an ordinary file.")
            if details.st_nlink != 1:
                raise CaseError(f"{shown(name)} has a second hard link. Use a copy of the file.")
            content = file.read(limit + 1)
    except FileNotFoundError:
        raise CaseError(f"{shown(name)} is missing.") from None
    except OSError:
        raise CaseError(
            f"{shown(name)} cannot be read. It must be an ordinary file, not a link."
        ) from None
    finally:
        os.close(opened)
    if len(content) > limit:
        raise CaseError(f"{shown(name)} is larger than {limit // MEGABYTE} MB.")
    return content


def text_of(name: str, content: bytes) -> str:
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        raise CaseError(f"{shown(name)} is not UTF-8 text.") from None


def evidence_files(folder: Path, kind: Literal["logs", "docs"]) -> list[str]:
    """The names of the log or document files. Nothing is read yet."""
    top = folder / kind
    if not os.path.lexists(top):
        return []
    if top.is_symlink() or not top.is_dir():
        raise CaseError(f"{kind} must be an ordinary folder.")

    def not_readable(problem: OSError) -> None:
        name = Path(problem.filename).relative_to(folder).as_posix()
        raise CaseError(f"{shown(name)} cannot be read.") from None

    names = []
    for current, folders, files in os.walk(top, onerror=not_readable):  # not into linked folders
        for name in [*folders, *files]:
            path = Path(current, name)
            relative = path.relative_to(folder).as_posix()
            if path.is_symlink():
                raise CaseError(f"{shown(relative)} is a link. Use a copy of the file.")
            if name in files and name != ".DS_Store":  # macOS adds that file by itself
                if not name.endswith(EVIDENCE_ENDINGS):
                    raise CaseError(
                        f"{shown(relative)}: logs and documents must be one of "
                        f"{', '.join(EVIDENCE_ENDINGS)}."
                    )
                names.append(relative)
    return sorted(names)


def read_evidence(folder: Path) -> Iterator[tuple[str, str]]:
    """The name and text of each log and document file."""
    left = ALL_EVIDENCE_LIMIT
    for name in evidence_files(folder, "logs") + evidence_files(folder, "docs"):
        content = read_case_file(folder, name, EVIDENCE_FILE_LIMIT)
        left -= len(content)
        if left < 0:
            raise CaseError(
                f"The logs and documents together are larger than {ALL_EVIDENCE_LIMIT // MEGABYTE} "
                "MB. Keep only the parts that matter."
            )
        yield name, text_of(name, content)


# --- What the files may contain


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,  # "200" is not 200
        hide_input_in_errors=True,
    )


def is_pointer(path: str) -> str:
    if not re.fullmatch(r"/(settings|request|permissions)(/([^~/]|~[01])*)+|/permissions", path):
        raise ValueError(
            "a path must start with /settings/, /request/ or /permissions, such as "
            "/request/headers/x-api-version"
        )
    return path


def is_reply_pointer(path: str) -> str:
    if not re.fullmatch(r"(/([^~/]|~[01])*)*", path):
        raise ValueError("a place in a reply must be a JSON Pointer, such as /error/code")
    return path


def with_small_names(headers: dict[str, str]) -> dict[str, str]:
    small = {name.lower(): value for name, value in headers.items()}
    if len(small) != len(headers):
        raise ValueError("a header name appears twice")
    return small


Seconds = Annotated[float, Field(ge=0, le=3600)]
Headers = Annotated[dict[str, str], AfterValidator(with_small_names)]


class Request(Strict):
    """A request template. It may contain the slots in docs/SECURITY.md section 2.1.

    They are written `{customer}`, `{resource:name}` and, in a change, `{value}`. If the tested
    request creates an item, `{marker}` is a unique name for it and `{id}` is the ID that the API
    gave it. In a change, `{operation}` is a new name for that one request, so that the API's own
    status check can find it. The credential is not written here: the target says where it goes.
    """

    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]
    path: str
    query: dict[str, str | list[str]] = {}
    headers: Headers = {}
    body: JsonValue = None  # `has_body` tells a missing body from an explicit null

    @property
    def has_body(self) -> bool:
        return "body" in self.model_fields_set

    @field_validator("path")
    @classmethod
    def path_is_plain(cls, path: str) -> str:
        if not path.startswith("/") or "?" in path or "#" in path:
            raise ValueError("the path must start with / and have no query. Use `query` for that")
        return path


class Response(Strict):
    status: int = Field(ge=100, le=599)
    headers: Headers = {}
    body: JsonValue = None


class Setup(Strict):
    """`working.json` or `failing.json`."""

    settings: dict[str, JsonValue] = {}
    permissions: JsonValue = None
    request: Request
    response: Response

    def compared(self) -> dict[str, JsonValue]:
        """What is compared to find causes. The response is only a symptom."""
        return self.model_dump(include={"settings", "permissions", "request"}, exclude_unset=True)


class ReplyCheck(Strict):
    """How a reply is recognised. It is applied after secrets are hidden."""

    status: int | None = Field(default=None, ge=100, le=599)
    body: dict[str, JsonValue] = {}  # place in the reply, and its exact value
    exists: list[str] = []  # places that must be there, with any value
    timeout: bool = False

    @model_validator(mode="after")
    def says_enough(self) -> ReplyCheck:
        for path in [*self.body, *self.exists]:
            is_reply_pointer(path)
        if self.timeout:
            if self.status is not None or self.body or self.exists:
                raise ValueError("a timeout has no status and no body")
        elif self.status is None or not (self.body or self.exists):
            raise ValueError(
                "a status alone is not enough. Also name something in the reply, in `body` or "
                "`exists`"
            )
        return self


class Credential(Strict):
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,99}$")]
    place: Literal["header", "query"] = "header"
    field: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,100}$")] = "Authorization"
    format: Literal["{credential}", "Bearer {credential}", "Basic"] = "Bearer {credential}"
    user_name: str | None = None

    @model_validator(mode="after")
    def basic_has_a_user_name(self) -> Credential:
        if (self.format == "Basic") != (self.user_name is not None):
            raise ValueError("`user_name` belongs to the format `Basic`, and only to that one")
        return self


class Target(Strict):
    address: Annotated[
        str,
        StringConstraints(
            pattern=r"^https?://([a-z0-9]([a-z0-9.-]{0,250}[a-z0-9])?|\[[0-9a-f:]+\])(:[0-9]{1,5})?$"
        ),
    ]
    network: Literal["public"] | Annotated[list[str], Field(min_length=1)]
    customer: Annotated[str, Field(min_length=1)] | None = None
    credential_only: bool = False  # the request does not name a customer
    ignores_capitals: bool | None = None  # whether this API ignores capitals in customer IDs
    credential: Credential
    resources: dict[str, Annotated[str, Field(min_length=1)]] = {}
    certificate: str | None = None

    @field_validator("network")
    @classmethod
    def addresses_are_exact(cls, network: str | list[str]) -> str | list[str]:
        if isinstance(network, list):
            for address in network:
                try:
                    if "%" in address:  # what follows it could be any text
                        raise ValueError
                    ipaddress.ip_address(address)
                except ValueError:
                    raise ValueError(
                        'the network must be "public" or a list of exact addresses'
                    ) from None
        return network

    @model_validator(mode="after")
    def customer_is_clear(self) -> Target:
        if (self.customer is None) != self.credential_only:
            raise ValueError(
                "name the `customer`, or set `credential_only` if no request contains one"
            )
        has_letters = self.customer and self.customer.lower() != self.customer.upper()
        if has_letters and self.ignores_capitals is None:
            raise ValueError(
                "the customer ID has letters, so `ignores_capitals` must say whether this API "
                "treats abc and ABC as the same customer"
            )
        if self.address.startswith("http://") and not (
            isinstance(self.network, list)
            and all(ipaddress.ip_address(address).is_loopback for address in self.network)
        ):
            raise ValueError("http:// is allowed only for this computer. Use https://")
        return self


class RequestChange(Strict):
    """A difference in the request. The engine edits its own copy, in either setup."""

    kind: Literal["request"]
    path: str

    @field_validator("path")
    @classmethod
    def is_in_the_request(cls, path: str) -> str:
        if not is_pointer(path).startswith("/request/"):
            raise ValueError("only a path in /request/ can be changed in the request")
        return path


def is_only_reading(check: Request) -> Request:
    if check.method != "GET":
        raise ValueError("a check must use GET, because it must not change anything")
    return check


class StatusCheck(Strict):
    """Asks the API what became of one request, by the name that whodiffit gave it."""

    request: Annotated[Request, AfterValidator(is_only_reading)]
    state_at: str
    ended: Annotated[list[JsonValue], Field(min_length=1)]  # finished or cancelled, for good

    @field_validator("state_at")
    @classmethod
    def place_is_valid(cls, path: str) -> str:
        return is_reply_pointer(path)

    @model_validator(mode="after")
    def names_the_operation(self) -> StatusCheck:
        if "{operation}" not in self.request.model_dump_json():
            raise ValueError("the request of a `status_check` must contain {operation}")
        return self


class CanBeUndone(Strict):
    """How to confirm a change, and when an unclear one can have no more effect."""

    wait_seconds: Seconds  # how long a change needs to take effect
    timeout_seconds: Annotated[float, Field(gt=0, le=300)]
    most_checks: Annotated[int, Field(ge=1, le=20)]
    # What can settle a request whose outcome is unknown (docs/ARCHITECTURE.md section 7). The first
    # two must come from the documentation of the API.
    longest_effect_seconds: Seconds | None = None  # after this, a request can have no more effect
    finished_when_seen: bool = False  # once its effect is seen, a request can have no more effect
    # Where the user can look up what became of one exact request, such as an audit log.
    audit_log: Annotated[str, Field(min_length=1, max_length=300)] | None = None
    status_check: StatusCheck | None = None

    def refuse_if_unnamed(self, *requests: Request) -> None:
        """Each request that changes something needs the name that the status check asks for."""
        if self.status_check is not None:
            if not all("{operation}" in request.model_dump_json() for request in requests):
                raise ValueError(
                    "with a `status_check`, each request that changes something must contain "
                    "{operation}, such as in an Idempotency-Key header"
                )

    def refuse_other_names(self, known: str, *requests: Request) -> None:
        """A name that whodiffit cannot fill in would be noticed only when an undo must be sent."""
        for name in ("{marker}", "{id}", "{operation}"):
            if name not in known and any(name in each.model_dump_json() for each in requests):
                raise ValueError(
                    f"{name} cannot be used in one of these requests, because whodiffit has "
                    "nothing to fill in there. Remove it"
                )

    def refuse_other_names_in_changes(self, known: str, *requests: Request) -> None:
        """The API gets a name for each request that changes something, if it can be asked later."""
        if self.status_check is None:
            return self.refuse_other_names(known, *requests)
        self.refuse_other_names(known + "{operation}", *requests)
        self.refuse_other_names(
            known.replace("{id}", "") + "{operation}", self.status_check.request
        )  # an item that was never found has no known ID

    def refuse_if_nothing_settles_it(self) -> None:
        if (self.longest_effect_seconds, self.audit_log, self.status_check) == (None, None, None):
            raise ValueError(
                "a lost reply would block this target for good. Say how to find out what became "
                "of a request: `longest_effect_seconds`, if the documentation of the API says how "
                "long one can stay active, `status_check`, if the API can tell what became of one "
                "request, or `audit_log`, the place where you can look up one exact request. "
                "`finished_when_seen` is not enough alone, because a request that "
                "did nothing is never seen"
            )


class CreatedItem(CanBeUndone):
    """How to find and remove an item that the tested request creates."""

    find: Request  # finds it by its marker
    items_at: str  # the list in that reply
    marker_at: str  # these are places in one item
    type_at: str
    type: str
    id_at: str
    customer_at: str | None = None  # left out if the API does not show the customer
    cleanup: Request

    @field_validator("items_at", "marker_at", "type_at", "id_at", "customer_at")
    @classmethod
    def place_is_valid(cls, path: str | None) -> str | None:
        return None if path is None else is_reply_pointer(path)

    @model_validator(mode="after")
    def requests_name_the_item(self) -> CreatedItem:
        is_only_reading(self.find)
        if "{marker}" not in self.find.model_dump_json():
            raise ValueError("`find` must contain {marker}")
        if "{id}" not in self.cleanup.path or self.cleanup.method == "GET":
            raise ValueError("`cleanup` must have {id} in its path, and must not use GET")
        self.refuse_if_unnamed(self.cleanup)
        self.refuse_other_names("{marker}", self.find)
        self.refuse_other_names_in_changes("{marker}{id}", self.cleanup)
        self.refuse_if_nothing_settles_it()
        return self


class Reset(Strict):
    """Removes what earlier readings left behind, before each reading."""

    request: Request
    wait_seconds: Seconds  # how long the reset needs to take effect
    timeout_seconds: Annotated[float, Field(gt=0, le=300)]
    # From the documentation of the API: after this, a tested request that failed or got no reply
    # can have no more effect. Without it, a late one could change the reading after the reset.
    longest_effect_seconds: Seconds

    @model_validator(mode="after")
    def changes_something(self) -> Reset:
        if self.request.method in ("GET", "HEAD"):
            raise ValueError("a reset must change something, so it cannot use GET or HEAD")
        return self


class Disposable(Strict):
    """An environment where nothing has to be removed (docs/ARCHITECTURE.md section 6.2).

    Every reading must still start from the same conditions, so there are two ways to do that.
    """

    why_safe: Annotated[str, Field(min_length=1, max_length=300)]  # shown when the user is asked
    unique_name: bool = False  # `{marker}` is new in every request, so leftovers make no difference
    reset: Reset | None = None

    @model_validator(mode="after")
    def has_one_way(self) -> Disposable:
        if self.unique_name == (self.reset is not None):
            raise ValueError(
                "say how each reading avoids what earlier ones left behind: either `unique_name = "
                "true`, with {marker} in the tested request, or a `reset`"
            )
        return self


class ChangeWithUndo(CanBeUndone):
    path: str
    setup: Role
    # Reads the value: before the change, after it, and after the undo.
    check: Annotated[Request, AfterValidator(is_only_reading)]
    value_at: str
    missing_status: int | None = None  # the status of `check` when the setting does not exist
    # The API writes this setting into a credential when it makes one, such as a permission in a
    # token. So the user makes a new one after the change, and types it.
    new_credential: bool = False

    @field_validator("path")
    @classmethod
    def path_is_valid(cls, path: str) -> str:
        return is_pointer(path)

    @field_validator("value_at")
    @classmethod
    def place_is_valid(cls, path: str) -> str:
        return is_reply_pointer(path)


class ServerChange(ChangeWithUndo):
    """A setting on the test server that the engine changes and puts back."""

    kind: Literal["server"]
    apply: Request
    undo: Request

    @model_validator(mode="after")
    def can_be_settled(self) -> ServerChange:
        self.refuse_if_unnamed(self.apply, self.undo)
        self.refuse_other_names("", self.check)
        self.refuse_other_names_in_changes("", self.apply, self.undo)
        self.refuse_if_nothing_settles_it()
        return self


class ManualChange(ChangeWithUndo):
    """A setting that the user changes and puts back, so the user also knows what became of it."""

    kind: Literal["manual"]
    what_to_do: Annotated[str, Field(min_length=1)]
    how_to_undo: Annotated[str, Field(min_length=1)]

    @model_validator(mode="after")
    def has_no_operation(self) -> ManualChange:
        if self.status_check is not None:
            raise ValueError("a manual change sends no request, so it has no `status_check`")
        self.refuse_other_names("", self.check)
        return self


type Change = Annotated[RequestChange | ServerChange | ManualChange, Field(discriminator="kind")]


class LimitsInFile(Strict):
    requests: Annotated[int, Field(ge=1)] = 600
    minutes: Annotated[float, Field(gt=0)] = 60
    agent_steps: Annotated[int, Field(ge=0)] = 25
    ai_dollars: Annotated[float, Field(ge=0)] = 2

    def values(self) -> LimitValues:
        return LimitValues(
            requests=self.requests,
            seconds=self.minutes * 60,
            ai_calls=self.agent_steps,
            ai_cost=int(self.ai_dollars * 1_000_000),
        )


class Rules(Strict):
    """`case.toml`."""

    name: Annotated[str, Field(min_length=1, max_length=200)]
    api: Annotated[str, Field(min_length=1, max_length=200)]
    endpoint: Annotated[str, Field(min_length=1, max_length=200)]
    # A tested request that changes data in any other way is refused.
    tested_request_changes: Literal[
        "nothing", "creates an item", "anything, in a disposable environment"
    ]
    created_item: CreatedItem | None = None
    disposable: Disposable | None = None
    request_timeout_seconds: Annotated[float, Field(gt=0, le=300)]
    targets: dict[Role, Target]
    pass_check: ReplyCheck = Field(alias="pass")
    failure_check: ReplyCheck = Field(alias="failure")
    changes: list[Change] = []
    groups: list[Annotated[list[str], Field(min_length=2)]] = []
    unordered: list[str] = []
    changes_every_run: list[str] = []
    hidden_values: list[Annotated[str, Field(min_length=1)]] = []
    customer_id_fields: list[str] = []
    limits: LimitsInFile = LimitsInFile()

    @model_validator(mode="after")
    def parts_fit_together(self) -> Rules:
        if self.targets.keys() != set(ROLES):
            raise ValueError("`targets` needs both `working` and `failing`")
        if (self.created_item is not None) != (self.tested_request_changes == "creates an item"):
            raise ValueError(
                "`created_item` is needed if the tested request creates an item, and only then"
            )
        is_disposable = self.tested_request_changes == "anything, in a disposable environment"
        if (self.disposable is not None) != is_disposable:
            raise ValueError(
                "`disposable` is needed if the tested request changes anything in a disposable "
                "environment, and only then"
            )
        for path in [*self.unordered, *self.changes_every_run, *sum(self.groups, [])]:
            is_pointer(path)
        seen = set()
        for change in self.changes:
            setups = ROLES if isinstance(change, RequestChange) else [change.setup]
            for setup in setups:
                if (change.path, setup) in seen:
                    raise ValueError("a path has two changes for the same setup")
                seen.add((change.path, setup))
        return self


class Case:
    """A checked case folder, with its real values. Nothing here may be saved or shown as it is."""

    def __init__(self, folder: Path, rules: Rules, working: Setup, failing: Setup):
        self.folder = folder
        self.rules = rules
        self.setups: dict[Role, Setup] = {"working": working, "failing": failing}

    def is_same_operation(self) -> bool:
        """Whether both requests look alike. If not, the user must confirm that they are."""
        first, second = (self.setups[role].request for role in ROLES)
        return (first.method, first.path) == (second.method, second.path)

    def known_values(self, credentials: dict[Role, str]) -> list[Known]:
        """Everything that must be hidden. Without `credentials`, all except these."""
        listed = self.rules.customer_id_fields
        # The names of headers are in small letters in every setup and reply.
        fields = frozenset({"customer", *listed, *map(str.lower, listed)})
        known = []
        for role, letter in zip(ROLES, "AB", strict=True):
            target = self.rules.targets[role]
            if role in credentials:
                known.append(
                    Known(
                        credentials[role],
                        f"CUSTOMER_{letter}_TOKEN",
                        is_credential=True,
                        user_name=target.credential.user_name,
                    )
                )
            if target.customer:
                known.append(Known(target.customer, f"CUSTOMER_{letter}_ID", fields=fields))
        known += [Known(value, fields=fields) for value in self.rules.hidden_values]
        for target in self.rules.targets.values():
            for name, value in target.resources.items():
                known.append(Known(value, fields=fields | {name, name.lower()}))
        for setup in self.setups.values():
            known += map(Known, values_in_secret_fields(setup.model_dump()))
        return known


# --- Loading


def load_case(folder: Path) -> Case:
    if not folder.is_dir():
        raise CaseError("The case folder does not exist.")
    text = text_of("case.toml", read_case_file(folder, "case.toml", SETUP_FILE_LIMIT))
    try:
        raw_rules = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise CaseError(f"case.toml is not valid TOML. Look at line {error.lineno}.") from None
    except RecursionError:
        raise CaseError("case.toml has too many levels.") from None
    rules = checked("case.toml", Rules, raw_rules)
    setups = [
        checked(name, Setup, json_of(name, read_case_file(folder, name, SETUP_FILE_LIMIT)))
        for name in ("working.json", "failing.json")
    ]
    case = Case(folder, rules, *setups)
    for role in ROLES:
        requests = [case.setups[role].request]
        if rules.created_item and "{marker}" not in requests[0].model_dump_json():
            raise CaseError(
                f"The tested request of the {role} setup creates an item, so it must contain "
                "{marker}, such as in a name. Otherwise the item cannot be found and removed."
            )
        if rules.disposable and rules.disposable.unique_name:
            if "{marker}" not in requests[0].model_dump_json():
                raise CaseError(
                    f"The tested request of the {role} setup must contain {{marker}}, because "
                    "`unique_name` says that each request has a new name."
                )
        if rules.disposable and rules.disposable.reset:
            requests.append(rules.disposable.reset.request)
        if rules.created_item:
            requests += [rules.created_item.find, rules.created_item.cleanup]
            if rules.created_item.status_check:
                if "{operation}" not in requests[0].model_dump_json():
                    raise CaseError(
                        f"The tested request of the {role} setup must contain {{operation}}, "
                        "because `created_item` has a `status_check`."
                    )
                requests.append(rules.created_item.status_check.request)
        for change in rules.changes:
            if not isinstance(change, RequestChange) and change.setup == role:
                requests.append(change.check)
                if change.status_check:
                    requests.append(change.status_check.request)
                if isinstance(change, ServerChange):
                    requests += [change.apply, change.undo]
        credential = rules.targets[role].credential
        for request in requests:
            fields = request.headers if credential.place == "header" else request.query
            if credential.field.lower() in {name.lower() for name in fields}:
                raise CaseError(
                    f"A request of the {role} setup contains the field of the credential. Remove "
                    "it. whodiffit adds the credential itself, from the environment variable."
                )
    return case


def json_of(name: str, content: bytes) -> JsonValue:
    """Strict JSON: a name that appears twice, or a number such as NaN, is refused."""

    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        found = dict(pairs)
        if len(found) != len(pairs):
            raise CaseError(f"{name}: a name appears twice in the same object.")
        return found

    def not_json(text: str) -> None:
        raise CaseError(f"{name}: NaN and Infinity are not JSON.")

    try:
        found = json.loads(text_of(name, content), object_pairs_hook=once, parse_constant=not_json)
        json.dumps(found, ensure_ascii=False).encode()
        return found
    except UnicodeEncodeError:
        raise CaseError(f"{name}: a text contains only half of a character.") from None
    except json.JSONDecodeError as error:
        raise CaseError(f"{name} is not valid JSON. Look at line {error.lineno}.") from None
    except RecursionError:
        raise CaseError(f"{name} has too many levels.") from None


def checked[Model: Strict](name: str, model: type[Model], raw: Any) -> Model:
    try:
        return model.model_validate(raw)
    except ValidationError as error:
        problems = [
            f"- {place(problem['loc'])}: {message(problem)}"
            for problem in error.errors(include_input=False, include_context=False)
        ]
        raise CaseError("\n".join([f"{name} has a problem:", *problems[:10]])) from None


def message(problem: Any) -> str:
    if problem["type"] == "union_tag_invalid":  # Pydantic's own text repeats the wrong value
        return "`kind` must be request, server or manual"
    return problem["msg"].removeprefix("Value error, ")


def field_names() -> set[str]:
    names, models = {"working", "failing", "request", "server", "manual"}, [Strict]
    while models:
        model = models.pop()
        models += model.__subclasses__()
        for name, field in getattr(model, "model_fields", {}).items():
            names.update({name, field.alias or name})
    return names


def place(location: tuple[int | str, ...]) -> str:
    """Where a problem is. A name that whodiffit does not know could be a secret."""
    known = field_names()
    parts = [str(part) if isinstance(part, int) or part in known else "?" for part in location]
    return ".".join(parts) or "the file"

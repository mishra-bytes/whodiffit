"""The only place that hides secrets (docs/SECURITY.md section 4).

Raw text is a plain `str`. Hidden text is a `Hidden`. Only this file makes one from raw text.
`db.py` makes one from text that it saved, and `report.py` from parts that are hidden already.
`second_check` runs on the complete text just before it leaves the program.
"""

import base64
import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from urllib.parse import quote

from pydantic import JsonValue

SHORTEST_CREDENTIAL = 6
# With at most five digits in a number, six or more digits are never part of one of our names.
MOST_NAMES = 99_999

ROLES = ("CUSTOMER_A_ID", "CUSTOMER_B_ID", "CUSTOMER_A_TOKEN", "CUSTOMER_B_TOKEN")
LOOKS_LIKE_A_NAME = re.compile(
    rf"\[((?:literal:)*(?:{'|'.join(ROLES)}|HIDDEN_\d+)(?::form-\d+)?)\]"
)

SECRET_FIELD = (
    r"(?:authorization|cookie|password|passwd|secret|token|credentials?"
    r"|(?:api|private|secret|access)[-_ ]?key)"
)
SECRET_FIELD_NAME = re.compile(rf"{SECRET_FIELD}$", re.IGNORECASE)
SCHEME = r"(?:(?:bearer|basic|digest|token)[ \t]+)?"
SCHEME_AND_REST = re.compile(rf"({SCHEME})(.*)", re.IGNORECASE | re.DOTALL)

# Each of these reads any text in a time that grows only with its length. Group 1 is the secret.
SECRET_SHAPES = [
    re.compile(
        r"(-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z))",
        re.DOTALL,
    ),
    re.compile(r"\bbearer(?:[ \t]+|%20|\+)([^\s\"',;<>\\]+)", re.IGNORECASE),
    re.compile(r"cookie\\*[\"']?[ \t]*[:=][ \t]*+(?![\\\"'])([^\r\n]+)", re.IGNORECASE),
    # A field in a log or an address, such as `password=...` or `"token": "..."`.
    re.compile(
        SECRET_FIELD + r"\\*[\"']?[ \t]*[:=][ \t]*+(?!(?:null|none|true|false)\b)"
        r"(?:"
        rf"\"{SCHEME}((?:[^\"\\\r\n]|\\.)+)"
        rf"|'{SCHEME}((?:[^'\\\r\n]|\\.)+)"
        rf"|\\+[\"']{SCHEME}([^\"'\\\r\n]+)"
        rf"|{SCHEME}([^\s&,;\"'}}\]\\]+)"
        r")",
        re.IGNORECASE,
    ),
]
DOTTED_TEXT = re.compile(r"(?<![\w-])(?:[\w-]++\.){2,}[\w-]*+", re.ASCII)


class SecretFound(Exception):
    """The second check found a known value. The text must be thrown away and the case stopped."""


class UnsafeValue(ValueError):
    """A value that cannot be hidden safely, so the case is refused."""


@dataclass(frozen=True)
class Hidden:
    """Text whose secrets are hidden. It is never hidden a second time."""

    text: str


@dataclass(frozen=True)
class Known:
    """A value that must be hidden everywhere."""

    value: str = field(repr=False)
    role: str | None = None  # one of ROLES. Without it, the value gets a numbered name.
    is_credential: bool = False
    user_name: str | None = None  # for `Basic` sign-in
    fields: frozenset[str] = frozenset()  # where an ID that is too short to hide everywhere is


def ways_to_write(known: Known) -> list[str]:
    """The forms in SECURITY.md section 4.2, the plain one first."""
    value = known.value
    escaped = json.dumps(value)[1:-1]
    in_capitals = re.sub(r"\\u[0-9a-f]{4}", lambda m: "\\u" + m[0][2:].upper(), escaped)
    forms = [value, escaped, in_capitals, json.dumps(value, ensure_ascii=False)[1:-1]]
    forms += [form.replace("/", "\\/") for form in forms[1:]]
    for safe in ("", "/"):
        address = quote(value, safe=safe)
        small = re.sub(r"%[0-9A-F]{2}", lambda m: m[0].lower(), address)
        forms += [address, small, address.replace("%20", "+"), small.replace("%20", "+")]
    whole = [value] if known.user_name is None else [value, f"{known.user_name}:{value}"]
    for text in whole:
        for encode in (base64.b64encode, base64.urlsafe_b64encode):
            padded = encode(text.encode()).decode()
            forms += [padded, padded.rstrip("=")]
    # As a name in a path to a field, which whodiffit writes itself.
    forms += [form.replace("~", "~0").replace("/", "~1") for form in forms[:4]]
    return list(dict.fromkeys(forms))


def could_be_in_a_name(value: str) -> bool:
    """Whether a name or marker that we could write contains this value, or the other way round."""
    short = re.sub(r"(?<!\d)\d{1,5}(?!\d)", "0", value)
    literals = "literal:" * (value.count("literal") + 1)
    names = [f"[{literals}{name}:form-0]" for name in (*ROLES, "HIDDEN_0")]
    names += [f"{name}]" for name in (*ROLES, "HIDDEN_0")]
    return any(short in name for name in names) or bool(LOOKS_LIKE_A_NAME.search(value))


class Hider:
    """Hides secrets for one case. The list that links names to values is only in memory."""

    def __init__(self, known_values: list[Known]):
        self._forms: list[str] = []  # every spelling that is hidden wherever it is found
        self._names: dict[tuple[str, str], str] = {}  # ("text" or "json", exact spelling) to name
        self._short: dict[tuple[str, str], Known] = {}  # (field, value) of IDs that are too short
        self._roles: set[str | None] = set()  # the roles that already stand for a value
        self._numbered = 0
        for known in known_values:
            self.add(known)

    def add(self, known: Known) -> None:
        is_short = len(known.value) < SHORTEST_CREDENTIAL
        if known.is_credential and is_short:
            raise UnsafeValue(
                f"A credential has fewer than {SHORTEST_CREDENTIAL} characters, so it cannot be "
                "hidden safely. Use a longer test credential."
            )
        forms = ways_to_write(known)
        if is_short:
            forms = [known.value]
            self._short.update({(name, known.value): known for name in known.fields})
        elif any(could_be_in_a_name(form) for form in forms):
            raise UnsafeValue(
                "A credential or listed value looks like one of the names that whodiffit writes "
                "in place of secrets. Use a different test value."
            )
        else:
            self._forms += forms
        if ("text", known.value) in self._names:
            return  # the same value was listed twice, and keeps its first name
        if known.role is not None and (known.role not in ROLES or known.role in self._roles):
            raise UnsafeValue("Two different values cannot have the same name, or it is unknown.")
        self._roles.add(known.role)
        role = known.role or self._next_number()
        for number, form in enumerate(forms, start=1):
            self._names.setdefault(("text", form), role if number == 1 else f"{role}:form-{number}")
        self._names.setdefault(("json", known.value), f"{role}:form-{len(forms) + 1}")

    def _next_number(self) -> str:
        if self._numbered >= MOST_NAMES:
            raise UnsafeValue(f"This case has more than {MOST_NAMES} different hidden values.")
        self._numbered += 1
        return f"HIDDEN_{self._numbered}"

    def _name(self, kind: str, spelling: str) -> str:
        """The same spelling always gets the same name, and two spellings never share one."""
        key = (kind, spelling)
        if key not in self._names:
            self._names[key] = self._next_number()
        return f"[{self._names[key]}]"

    def hide(self, raw: str | Hidden) -> Hidden:
        """Hide every secret in a text."""
        if isinstance(raw, Hidden):
            return raw
        return self._hide_stretches(raw, [])

    def _hide_stretches(self, raw: str, more: list[tuple[int, int]]) -> Hidden:
        # First all secrets, then the text between them. The other order could break up a secret
        # that has brackets in it, so that it is missed (SECURITY.md section 4.3).
        parts, position = [], 0
        for start, end in self._stretches(raw, more):
            parts += [mark_names(raw[position:start]), self._name("text", raw[start:end])]
            position = end
        return Hidden("".join([*parts, mark_names(raw[position:])]))

    def hide_path(self, raw: str) -> Hidden:
        """Hide the path of an address, also IDs that are too short to hide everywhere.

        Such an ID is hidden if it is a whole name between two slashes.
        """
        short = {value for _, value in self._short}
        found, start = [], 0
        for name in raw.split("/"):
            if name in short:
                found.append((start, start + len(name)))
            start += len(name) + 1
        return self._hide_stretches(raw, found)

    def _stretches(self, raw: str, more: list[tuple[int, int]]) -> list[list[int]]:
        """Where the secrets are. Secrets that overlap become one stretch."""
        found = list(more)
        for form in self._forms:
            start = raw.find(form)
            while start != -1:
                found.append((start, start + len(form)))
                start = raw.find(form, start + 1)
        found += secret_shapes(raw)
        stretches: list[list[int]] = []
        for start, end in sorted(found):
            if stretches and start < stretches[-1][1]:
                stretches[-1][1] = max(end, stretches[-1][1])
            else:
                stretches.append([start, end])
        return stretches

    def hide_json(
        self, raw: JsonValue | dict[str, JsonValue | Hidden], path: Sequence[str] = ()
    ) -> Hidden:
        """Hide every secret in a JSON value. The hidden text is JSON too.

        A part that is `Hidden` already stays as it is.

        `path` holds the names of the fields that the value is in, outermost first.
        """
        return Hidden(json.dumps(self._hide_value(raw, field_of(path))))

    def _hide_value(self, value: JsonValue, field_name: str) -> JsonValue:
        if isinstance(value, Hidden):
            return value.text
        if value is None or value == "" or isinstance(value, bool):
            return value
        if field_name.startswith("/"):  # the path of a field, such as in a check
            field_name = field_of(field_name.split("/"))
        if SECRET_FIELD_NAME.search(field_name):
            if isinstance(value, str):
                scheme, rest = SCHEME_AND_REST.fullmatch(value).groups()
                return scheme + self._name("text", rest) if rest else self._name("text", value)
            return self._name("json", json.dumps(value))
        if isinstance(value, dict):
            return {self.hide(key).text: self._hide_value(v, key) for key, v in value.items()}
        if isinstance(value, list):
            return [self._hide_value(item, field_name) for item in value]
        spelling = value if isinstance(value, str) else json.dumps(value)
        kind = "text" if isinstance(value, str) else "json"
        if (field_name, spelling) in self._short:
            return self._name(kind, spelling)
        if isinstance(value, str):
            is_path = field_name == "path" and value.startswith("/")
            return (self.hide_path(value) if is_path else self.hide(value)).text
        if any(form in spelling for form in self._forms):
            return self._name("json", spelling)
        return value

    def second_check(self, text: str | Hidden) -> str:
        """The complete text, checked again just before it is saved, shown or sent."""
        text = text.text if isinstance(text, Hidden) else text
        if any(form in text for form in self._forms):
            raise SecretFound("A secret was still visible, so the text was thrown away.")
        return text


def field_of(path: Sequence[str]) -> str:
    """The name that says what a value is, from the names of the fields that it is in."""
    secret_fields = [name for name in path if SECRET_FIELD_NAME.search(name)]
    return (secret_fields or [name for name in path if not name.isdigit()] or [""])[-1]


def secret_shapes(text: str) -> list[tuple[int, int]]:
    """Where a text looks like a secret, whether or not the value is known."""
    found = [match.span(match.lastindex) for s in SECRET_SHAPES for match in s.finditer(text)]
    for match in DOTTED_TEXT.finditer(text):  # a signed token (JWT) starts with `eyJ`
        token = match[0].find("eyJ")
        if token != -1 and match[0].count(".", token) >= 2:
            found.append((match.start() + token, match.end()))
    return found


LEFT_OUT = "(left out, because it looks like a secret)"


def check_saved(saved: Hidden, path: Sequence[str] = ()) -> str:
    """Saved text, checked again by field name and shape just before it is shown.

    This is for commands that hold no credential, so they cannot look for the known values. `path`
    is as in `hide_json`. Names such as `[CUSTOMER_A_ID]` stay.
    """
    try:
        document = json.loads(saved.text)
    except ValueError, RecursionError:
        return without_secrets(saved.text)
    secret_fields = [name for name in path if SECRET_FIELD_NAME.search(name)]
    return json.dumps(_checked_value(document, (secret_fields or [""])[-1]))


def _checked_value(value: JsonValue, field_name: str) -> JsonValue:
    if value is None or value == "" or isinstance(value, bool):
        return value
    if SECRET_FIELD_NAME.search(field_name):
        rest = SCHEME_AND_REST.fullmatch(value)[2] if isinstance(value, str) else ""
        name = LOOKS_LIKE_A_NAME.fullmatch(rest)
        return value if name and not name[1].startswith("literal:") else LEFT_OUT
    if isinstance(value, dict):
        return {without_secrets(key): _checked_value(v, key) for key, v in value.items()}
    if isinstance(value, list):
        return [_checked_value(item, field_name) for item in value]
    return without_secrets(value) if isinstance(value, str) else value


def without_secrets(text: str) -> str:
    # What was hidden before still has the shape of a secret, such as `Bearer [HIDDEN_1]`.
    names = {
        place
        for match in LOOKS_LIKE_A_NAME.finditer(text)
        if not match[1].startswith("literal:")
        for place in range(*match.span())
    }
    parts, position = [], 0
    for start, end in sorted(secret_shapes(text)):
        if end > position and not names.issuperset(range(start, end)):
            parts += [text[position : max(start, position)], LEFT_OUT]
            position = end
    return "".join([*parts, text[position:]])


def has_hidden_value(hidden: str) -> bool:
    """Whether one of our names stands in this text for a hidden value."""
    return any(not match[1].startswith("literal:") for match in LOOKS_LIKE_A_NAME.finditer(hidden))


def values_in_secret_fields(document: JsonValue, is_secret: bool = False) -> Iterator[str]:
    """Texts under a field name such as `api_key`. They can appear elsewhere under another name."""
    if isinstance(document, dict):
        for name, value in document.items():
            yield from values_in_secret_fields(
                value, is_secret or bool(SECRET_FIELD_NAME.search(name))
            )
    elif isinstance(document, list):
        for item in document:
            yield from values_in_secret_fields(item, is_secret)
    elif is_secret and isinstance(document, str):
        value = SCHEME_AND_REST.fullmatch(document)[2]
        # A slot such as {customer} is not a value, and a very short text is part of many others.
        if len(value) >= SHORTEST_CREDENTIAL and "{" not in value:
            yield value


def mark_names(gap: str) -> str:
    """Mark real text that looks like one of our names, so that it is never read as one."""
    return LOOKS_LIKE_A_NAME.sub(r"[literal:\1]", gap)

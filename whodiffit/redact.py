"""The only place that hides secrets (docs/SECURITY.md section 4).

Raw text is a plain `str`. Hidden text is a `Hidden`. Only this file makes one from raw text.
`db.py` makes one from text that it saved, and `report.py` and `reader.py` from parts that are
hidden already.
`second_check` runs on the complete text just before it leaves the program.
"""

import base64
import json
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Literal
from urllib.parse import quote

from pydantic import JsonValue

SHORTEST_CREDENTIAL = 6
# With at most five digits in a number, six or more digits are never part of one of our names.
MOST_NAMES = 99_999
# JSON can hold a text that is JSON too, and so on. A secret deeper than this hides the whole text.
MOST_LEVELS = 8

ROLES = ("CUSTOMER_A_ID", "CUSTOMER_B_ID", "CUSTOMER_A_TOKEN", "CUSTOMER_B_TOKEN")
# Ends the name of a part that has a secret in it, and nobody can tell where that secret ends.
LEFT_OUT_PART = ":left-out"
LOOKS_LIKE_A_NAME = re.compile(
    rf"\[((?:literal:)*(?:{'|'.join(ROLES)}|HIDDEN_\d+)(?::form-\d+|{LEFT_OUT_PART})?)\]"
)
A_NAME = LOOKS_LIKE_A_NAME.pattern.replace("((?:", "(?:(?:", 1)  # without a group

SECRET_FIELD = (
    r"(?:authorization|cookie|password|passwd|secret|token|credentials?"
    r"|(?:api|private|secret|access)[-_ ]?key)"
)
SECRET_FIELD_NAME = re.compile(rf"{SECRET_FIELD}$", re.IGNORECASE)
SCHEME = r"(?:(?:bearer|basic|digest|token)[ \t]+)?"
SCHEME_AND_REST = re.compile(rf"({SCHEME})(.*)", re.IGNORECASE | re.DOTALL)

BLOCK_SIGN = r"[|>][-+\d]{0,2}[ \t]*+(?:#[^\r\n]*+)?(?=\r?\n)"
BLOCK_LINE = r"(?:[ \t]*+\r?\n)*+(?P=indent)[ \t]++\S[^\r\n]*+"  # after any empty lines

# Each of these reads any text in a time that grows only with its length. Group 1 is the secret.
SECRET_SHAPES = [
    re.compile(
        r"(-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?"
        r"(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z))",
        re.DOTALL,
    ),
    re.compile(r"\bbearer(?:[ \t]+|%20|\+)([^\s\"',;<>\\\x00]+)", re.IGNORECASE),
    re.compile(
        r"cookie\\*[\"']?[ \t]*[:=][ \t]*+"
        rf"(?![\\\"'\x00]|(?:null|none|true|false|-?[\d.]++|{A_NAME})[ \t]*+(?:[,}}\])]|$))"
        r"([^\r\n]+)",
        re.IGNORECASE | re.MULTILINE,
    ),
    # A sign-in header with another scheme, such as `ApiKey ...`. Its value can have many parts, so
    # everything up to the end of the line is hidden.
    re.compile(
        r"authorization\\*[\"']?[ \t]*[:=][ \t]*+"
        r"(?!(?:bearer|basic|token|null|none|true|false)[ \t])"
        r"([a-z][\w-]*+[ \t]+[^\s\x00][^\r\n]*)",
        re.IGNORECASE,
    ),
    # A field in a log or an address, such as `password=...` or `"token": "..."`.
    re.compile(
        # In JSON, the value can be on the next line.
        SECRET_FIELD + r"(?:\\*\"\s*:\s*+|\\*[\"']?[ \t]*[:=][ \t]*+)"
        r"(?!(?:null|none|true|false)[)>|.:]*+(?:[\s&,;\"'}\]\\\x00]|\Z))"
        rf"(?!{BLOCK_SIGN})"
        # Python shows bytes as `b'...'`.
        r"(?:[bru]{1,2}(?=\\*[\"']))?+"
        r"(?:"
        rf"\"{SCHEME}((?:[^\"\\\r\n]|\\.)+)"
        rf"|'{SCHEME}((?:[^'\\\r\n]|\\.)+)"
        # In escaped JSON, it ends at a quotation mark with as many backslashes, or at a bare one.
        rf"|(?P<slashes>\\+)(?P<mark>[\"']){SCHEME}(?P<escaped>.+?)"
        r"(?=(?<!\\)(?P=slashes)(?P=mark)|(?<!\\)\"|[\r\n]|\Z)"
        rf"|{SCHEME}([^\s&,;\"'}}\]\\\x00]+)"
        r")",
        re.IGNORECASE,
    ),
    # A text over several lines in YAML, such as `password: |`. It ends at a line that starts no
    # further to the right than its field.
    re.compile(
        rf"^(?P<indent>[ \t]*+)(?:- [ \t]*+)?[\"']?[\w.-]*?{SECRET_FIELD}[\"']?[ \t]*:[ \t]*+"
        rf"{BLOCK_SIGN}\r?\n({BLOCK_LINE}(?:\r?\n{BLOCK_LINE})*+)",
        re.IGNORECASE | re.MULTILINE,
    ),
    # A header as Python shows it, such as `(b'cookie', b'...')`.
    re.compile(
        rf"\([bru]{{0,2}}[\"'][\w-]*?{SECRET_FIELD}[\"'],[ \t]*+[bru]{{0,2}}"
        r"(?:\"((?:[^\"\\\r\n]|\\.)+)\"|'((?:[^'\\\r\n]|\\.)+)')",
        re.IGNORECASE,
    ),
]
# Text with none of these has nothing to hide by its field name or shape.
# JSON can write a letter as `\u0061`.
HAS_A_SECRET = re.compile(rf"{SECRET_FIELD}|bearer|PRIVATE KEY|eyJ|\\u00[4-7]", re.IGNORECASE)

# JSON inside a text is read as JSON, and not with the patterns above. They see this sign instead.
IN_JSON = "\0"
JSON_TOKEN = re.compile(
    r"[ \t\r\n]*+(?:"
    r"(\"(?:[^\"\\\x00-\x1f]|\\(?:[\"\\/bfnrt]|u[0-9a-fA-F]{4}))*+\")"
    # A number, a word, or one of our names, which stands for a number or a whole list or object.
    r"|(-?(?:0|[1-9]\d*+)(?:\.\d++)?(?:[eE][+-]?\d++)?(?![\w.])|(?:true|false|null)\b"
    rf"|{A_NAME})"
    r"|([\[\]{},:]))"
)
# Text up to a quotation mark without a backslash, or up to the end of the line.
UP_TO_A_MARK = re.compile(r"(?:[^\"\\\r\n]|\\.)++")
# In JSON with a mistake, everything after the first of these is left out.
SECRET_NAME = re.compile(
    rf"{SECRET_FIELD}(?:\\*[\"']|\s*:\s*+(?!{A_NAME})\\*[\"'\[{{])", re.IGNORECASE
)
LOOKS_LIKE_JSON = re.compile(r"[\[{][\s\[{]*+\"")
# How JSON ends that was only cut off, at the end of a line or of everything: after a whole part, or
# inside a text or a word.
CUT_PART = r"(?:\"(?:[^\"\\\r\n]|\\.)*+\\?|[a-z]{1,4})?"
CUT_OFF = re.compile(rf"\s*+{CUT_PART}\Z|[ \t]*+{CUT_PART}(?=[\r\n])")
# If the next quotation mark in the line has a backslash, the text before it did not end: one of its
# marks has lost its own backslash. The same is true if a letter comes right after the mark.
NEXT_IS_ESCAPED = r"(?:[^\"\\\r\n]|\\++[^\"\\\r\n])*+\\+\""
IS_NOT_THE_END = re.compile(rf"\"(?:[^\s,;:)}}\]&.<>\\]|{NEXT_IS_ESCAPED})")
MARK_OR_LINE_END = re.compile(r"[\"\r\n]|\Z")
ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|(.))", re.DOTALL)
ESCAPED = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}

OPENS_A_SECRET = re.compile(
    rf"{SECRET_FIELD}\\*[\"']?\s*[:=]\s*+(?=[\[{{{IN_JSON}])", re.IGNORECASE
)
# A bracket inside a text in quotation marks does not count. Every sign after a backslash is
# skipped, so that a line with many of them is not read again from each one. A quotation mark
# alone means that nobody can tell what is inside a text.
BRACKET = re.compile(
    r"\\."
    r"|\"(?:[^\"\\\r\n]|\\.)*+\"(?=\s*(?:[\]}),:]|\Z))"
    r"|(?<=[\[{(,:=\s])'(?:[^'\\\r\n]|\\.|'')*+'(?=\s*(?:[\]}),:]|\Z))"
    r"|\"|(?<=[\[{(,:=\s])'"
    r"|[\[\]{}\n]"
)
# How a line starts that is surely no part of JSON in the lines before it: with a date, a time or a
# level, as in a log, or with the end of a block in Markdown.
NEW_RECORD = re.compile(
    r"[ \t]*+(?:[\[(<]?(?:\d{1,4}([-/.:])\d{1,2}\1\d|\d{1,2}:\d\d\b|[A-Z][a-z]{2} [ \d]\d "
    r"|(?:TRACE|DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|CRITICAL|FATAL)\b)|```)"
)
# A letter that is written as a code, such as `\u0061`, also in text that is escaped several times.
LETTER_CODE = re.compile(r"(?<!\\)\\++u00([46][1-9a-f]|[57][0-9af])", re.IGNORECASE)
MARK_OR_BRACKET = re.compile(r"(\\*+)\"|\\++|([\[\]{}\n])")
REST_OF_LINE = re.compile(r"[^\r\n]*+")
CLOSES = re.compile(r"\r?\n[ \t]*+[\]}]")
LINE_ENDS = re.compile(r"\\?\r?\n")
INDENT = re.compile(r"[ \t]*+")
DOTTED_TEXT = re.compile(r"(?<![\w-])(?:[\w-]++\.){2,}[\w-]*+", re.ASCII)


# Where something to hide starts and ends, and whether it is a whole part that is left out.
type Place = tuple[int, int, bool]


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


def as_unicode(value: str) -> list[str]:
    """The same letters with their accents as one character (NFC) or as two (NFD)."""
    composed, divided = (unicodedata.normalize(form, value) for form in ("NFC", "NFD"))
    return list(dict.fromkeys([value, composed, divided]))


def ways_to_write(known: Known) -> list[str]:
    """The forms in SECURITY.md section 4.2, the plain one first."""
    forms = [form for each in as_unicode(known.value) for form in encoded(each, known.user_name)]
    return list(dict.fromkeys(forms))


def encoded(value: str, user_name: str | None) -> list[str]:
    escaped = json.dumps(value)[1:-1]
    in_capitals = re.sub(r"\\u[0-9a-f]{4}", lambda m: "\\u" + m[0][2:].upper(), escaped)
    forms = [value, escaped, in_capitals, json.dumps(value, ensure_ascii=False)[1:-1]]
    forms += [form.replace("/", "\\/") for form in forms[1:]]
    for safe in ("", "/"):
        address = quote(value, safe=safe)
        small = re.sub(r"%[0-9A-F]{2}", lambda m: m[0].lower(), address)
        forms += [address, small, address.replace("%20", "+"), small.replace("%20", "+")]
    whole = [value] if user_name is None else [value, f"{user_name}:{value}"]
    for text in whole:
        for encode in (base64.b64encode, base64.urlsafe_b64encode):
            padded = encode(text.encode()).decode()
            forms += [padded, padded.rstrip("=")]
    # As a name in a path to a field, which whodiffit writes itself.
    return forms + [form.replace("~", "~0").replace("/", "~1") for form in forms[:4]]


def in_codes(value: str) -> re.Pattern:
    """This value, whichever of its characters are written as codes such as `%2F` or `\\u002f`.

    Text can be escaped several times, so there can be many backslashes. Their number has a limit,
    so that a text with nothing else is read in a short time.
    """
    signs = []
    for match in re.finditer(r"\\+|[^\\]", value):
        sign, count = match[0], len(match[0])
        if sign[0] == "\\":
            signs.append(rf"(?:(?i:(?:%5C){{{count}}})|(?:\\{{1,15}}u005[cC]){{{count}}}")
            signs.append(rf"|\\{{{count},{16 * count}}})")
            continue
        in_address = "".join(f"%{byte:02X}" for byte in sign.encode())
        units = sign.encode("utf-16-be").hex(" ", 2).split()
        in_json = "".join(rf"\\{{1,15}}u(?i:{unit})" for unit in units)
        plus = r"|\+" if sign == " " else ""
        slashes = r"\\{0,15}" if sign in '"/' and signs else ""
        signs.append(rf"(?:{slashes}{re.escape(sign)}|(?i:{in_address})|{in_json}{plus})")
    return re.compile("".join(signs))


def could_be_in_a_name(value: str) -> bool:
    """Whether a name or marker that we could write contains this value, or the other way round."""
    short = re.sub(r"(?<!\d)\d{1,5}(?!\d)", "0", value)
    literals = "literal:" * (value.count("literal") + 1)
    names = [f"[{start}{name}:form-0]" for start in ("", literals) for name in (*ROLES, "HIDDEN_0")]
    names += [f"[{name}]" for name in (*ROLES, "HIDDEN_0", f"HIDDEN_0{LEFT_OUT_PART}")]
    return any(short in name for name in names) or bool(LOOKS_LIKE_A_NAME.search(value))


class Hider:
    """Hides secrets for one case. The list that links names to values is only in memory."""

    def __init__(self, known_values: list[Known]):
        self._forms: list[str] = []  # every spelling that is hidden wherever it is found
        self._in_codes: list[re.Pattern] = []  # the same values, with characters written as codes
        self._names: dict[tuple[str, str], str] = {}  # ("text" or "json", exact spelling) to name
        self._short: dict[tuple[str, str], Known] = {}  # (field, value) of IDs that are too short
        self._short_in_text: list[tuple[re.Pattern, re.Pattern]] = []  # such a field, and the value
        self._roles: set[str | None] = set()  # the roles that already stand for a value
        self._numbered = 0
        self._level = 0  # how many texts the one that is read now is in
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
            forms = as_unicode(known.value)
            self._short |= {(name, form): known for name in known.fields for form in forms}
            if known.fields:
                names = "|".join(map(re.escape, sorted(known.fields)))
                self._short_in_text.append(
                    (
                        re.compile(
                            rf"(?<![\w-])(?:{names})\\*[\"']?\s*[:=]\s*+"
                            r"(?:\[[^\[\]{}]*+|\\*[\"']?[^\s\"'\\,;&}\]]++)"
                        ),
                        re.compile(
                            rf"(?<![\w.-])(?:{'|'.join(map(re.escape, forms))})(?!\w|[.-]\w)"
                        ),
                    )
                )
        elif any(could_be_in_a_name(form) for form in forms):
            raise UnsafeValue(
                "A credential or listed value looks like one of the names that whodiffit writes "
                "in place of secrets. Use a different test value."
            )
        else:
            self._forms += forms
            self._in_codes += map(in_codes, as_unicode(known.value))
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
            self._names[key] = self._next_number() + (LEFT_OUT_PART if kind == "part" else "")
        return f"[{self._names[key]}]"

    def hide(self, raw: str | Hidden) -> Hidden:
        """Hide every secret in a text."""
        if isinstance(raw, Hidden):
            return raw
        return self._hide_stretches(raw, [])

    def hide_ai(self, raw: str) -> Hidden:
        """Hide every secret in what the AI wrote. It has only seen names, so a name stays one."""
        return self._hide_stretches(raw, [], names_stay=True)

    def hide_lines(self, raw: str | Hidden) -> Hidden:
        """Hide every secret in a file, and keep the number of each line.

        After the name of a secret with several lines, such as a private key, come as many empty
        lines as it had more. They always follow this name, so this can be undone exactly too.
        """
        if isinstance(raw, Hidden):
            return raw
        return self._hide_stretches(raw, [], keep_lines=True)

    def _hide_stretches(
        self, raw: str, more: list[Place], keep_lines: bool = False, names_stay: bool = False
    ) -> Hidden:
        # First all secrets, then the text between them. The other order could break up a secret
        # that has brackets in it, so that it is missed (SECURITY.md section 4.3).
        parts, position = [], 0
        names = places_of_names(raw) if names_stay else frozenset()
        mark = str if names_stay else mark_names
        for start, end, is_part in self._stretches(raw, more):
            if is_only_a_name(raw, start, end, names):
                continue  # such as in `Bearer [HIDDEN_1]`, which has the shape of a secret
            kind = "part" if is_part else "text"
            parts += [mark(raw[position:start]), self._name(kind, raw[start:end])]
            if keep_lines:
                parts.append("\n" * raw.count("\n", start, end))
            position = end
        return Hidden("".join([*parts, mark(raw[position:])]))

    def hide_path(self, raw: str) -> Hidden:
        """Hide the path of an address, also IDs that are too short to hide everywhere.

        Such an ID is hidden if it is a whole name between two slashes.
        """
        return self._hide_stretches(raw, self._short_in_path(raw))

    def _short_in_path(self, raw: str) -> list[Place]:
        short = {value for _, value in self._short}
        found, start = [], 0
        for name in raw.split("/"):
            if name in short:
                found.append((start, start + len(name), False))
            start += len(name) + 1
        return found

    def _stretches(self, raw: str, more: list[Place]) -> list[Place]:
        """Where the secrets are. Secrets that overlap become one stretch."""
        found = [*more, *self._secrets(raw)]
        found += [(*match.span(), False) for match in self._with_codes(raw)]
        for form in self._forms:
            start = raw.find(form)
            while start != -1:
                found.append((start, start + len(form), False))
                start = raw.find(form, start + 1)
        stretches: list[Place] = []
        for start, end, is_part in sorted(found):
            if stretches and start < stretches[-1][1]:
                first, last, was_part = stretches.pop()
                stretches.append((first, max(end, last), is_part or was_part))
            else:
                stretches.append((start, end, is_part))
        return stretches

    def _with_codes(self, text: str) -> Iterator[re.Match]:
        if "%" in text or "+" in text or "\\u" in text:
            for value in self._in_codes:
                start = 0
                while match := value.search(text, start):
                    yield match
                    start = match.start() + 1

    def _secrets(self, text: str) -> list[Place]:
        """Secrets that are found by their field name or their shape, and short IDs."""
        if not self._short and not HAS_A_SECRET.search(text):
            return []
        if self._level == MOST_LEVELS:
            return [(0, len(text), True)]
        self._level += 1
        try:
            return self._secrets_at_this_level(text)
        finally:
            self._level -= 1

    def _secrets_at_this_level(self, text: str) -> list[Place]:
        found: list[Place] = []
        names, broken = [], []  # secret names outside complete JSON, and parts with a mistake
        parts, position, ends = [], 0, {}
        plain, at_plain = without_letter_codes(text)
        all_names = [at_plain[match.end()] for match in SECRET_NAME.finditer(plain)]
        for start, end, kind in inner_texts(text, self._level > 1):
            if kind == "broken":
                broken.append((start, end))
                continue
            if kind == "escaped":
                inner, at = without_escapes(text[start:end])
                found += [
                    (start + at[a], start + at[b], part) for a, b, part in self._secrets(inner)
                ]
                first = bisect_right(all_names, start)
                names += [name for name in all_names[first : first + 1] if name <= end + 1]
            else:
                found += self._secrets_in_json(text, start, end)
            ends[start] = end
            parts += [text[position:start], IN_JSON * (end - start)]
            position = end
        around, at = without_letter_codes("".join([*parts, text[position:]]))
        names = sorted([*names, *(at[match.end()] for match in SECRET_NAME.finditer(around))])
        for start, end in broken:
            first = bisect_left(names, start)
            if first < len(names) and names[first] < end:
                found.append((names[first], end, True))
        ends = {bisect_left(at, start): bisect_left(at, end) for start, end in ends.items()}
        shown = secret_shapes(around) + secret_blocks(around, ends)
        for place, value in self._short_in_text:
            for match in place.finditer(around):
                shown += [(*each.span(), False) for each in value.finditer(around, *match.span())]
        return found + [(at[start], at[end], is_part) for start, end, is_part in shown]

    def _secrets_in_json(self, text: str, start: int, end: int) -> Iterator[Place]:
        """The secrets that `_hide_value` would hide, in JSON that stays as it is written."""
        if not self._short and not HAS_A_SECRET.search(text, start, end):
            return
        # Each open bracket, the field that it is in, and where it is. Then, for an object that is a
        # name with its value: whether the name is a secret field, and what to hide in the value.
        opened: list[tuple[str, str, int, list[bool], list[Place]]] = []
        name, is_key, position = "", False, start
        secret: tuple[int, int] | None = None  # where a secret list or object starts, and its depth
        while position < end:
            match = JSON_TOKEN.match(text, position)
            position = match.end()
            string, other, sign = match.groups()
            if sign in ("[", "{"):
                if secret is None and SECRET_FIELD_NAME.search(name):
                    secret = match.start(3), len(opened)
                opened.append((sign, name, match.start(3), [], []))
                is_key = sign == "{"
            elif sign in ("]", "}"):
                _, name, first, is_pair, in_value = opened.pop()
                if secret is None and is_pair:
                    yield from in_value
                if secret is not None and secret[1] == len(opened):
                    yield secret[0], position, False
                    secret = None
                if opened and opened[-1][0] == "{" and name.lower() == "value":
                    opened[-1][4].append((first, position, False))
                is_key = False
            elif sign is not None:
                is_key = sign == "," and opened[-1][0] == "{"
            elif secret is not None:
                continue
            elif string is not None:
                value, at = without_escapes(string[1:-1])
                first = match.start(1) + 1
                if is_key:
                    name = field_of(value.split("/")) if value.startswith("/") else value
                    places = self._stretches(value, [])
                else:
                    places = self._secrets_in_value(value, name)
                    if opened[-1][0] == "{" and names_a_secret(name, value):
                        opened[-1][3].append(True)
                    if opened[-1][0] == "{" and name.lower() == "value":
                        hidden = self._secrets_in_value(value, "secret")
                        opened[-1][4].extend(
                            (first + at[a], first + at[b], part) for a, b, part in hidden
                        )
                yield from ((first + at[a], first + at[b], part) for a, b, part in places)
            elif other not in ("true", "false", "null"):
                if opened[-1][0] == "{" and name.lower() == "value":
                    opened[-1][4].append((*match.span(2), False))
                if SECRET_FIELD_NAME.search(name) or (name, other) in self._short:
                    yield *match.span(2), False

    def _secrets_in_value(self, value: str, name: str) -> list[Place]:
        if not value:
            return []
        if SECRET_FIELD_NAME.search(name):
            rest = SCHEME_AND_REST.fullmatch(value).start(2)
            return [(rest if rest < len(value) else 0, len(value), False)]
        if (name, value) in self._short:
            return [(0, len(value), False)]
        is_path = name == "path" and value.startswith("/")
        return self._stretches(value, self._short_in_path(value) if is_path else [])

    def hide_json(
        self, raw: JsonValue | dict[str, JsonValue | Hidden], path: Sequence[str] = ()
    ) -> Hidden:
        """Hide every secret in a JSON value. The hidden text is JSON too.

        A part that is `Hidden` already stays as it is.

        `path` holds the names of the fields that the value is in, outermost first.
        """
        return Hidden(json.dumps(self._hide_value(raw, field_of(path))))

    def hide_ai_json(self, raw: JsonValue | dict[str, JsonValue | Hidden]) -> Hidden:
        """The same for JSON from the AI. A name stays a name."""
        return Hidden(json.dumps(self._hide_value(raw, "", names_stay=True)))

    def _hide_value(self, value: JsonValue, field_name: str, names_stay: bool = False) -> JsonValue:
        if isinstance(value, Hidden):
            return value.text
        if value is None or value == "" or isinstance(value, bool):
            return value
        if field_name.startswith("/"):  # the path of a field, such as in a check
            field_name = field_of(field_name.split("/"))
        if SECRET_FIELD_NAME.search(field_name):
            if isinstance(value, str):
                scheme, rest = SCHEME_AND_REST.fullmatch(value).groups()
                if names_stay and LOOKS_LIKE_A_NAME.fullmatch(rest):
                    return value
                return scheme + self._name("text", rest) if rest else self._name("text", value)
            return self._name("json", json.dumps(value, sort_keys=True))
        if isinstance(value, dict):
            hide = self.hide_ai if names_stay else self.hide
            return {
                hide(k).text: self._hide_value(v, field, names_stay)
                for k, field, v in fields(value)
            }
        if isinstance(value, list):
            return [self._hide_value(item, field_name, names_stay) for item in value]
        spelling = value if isinstance(value, str) else json.dumps(value)
        kind = "text" if isinstance(value, str) else "json"
        if (field_name, spelling) in self._short:
            return self._name(kind, spelling)
        if isinstance(value, str) and names_stay:
            return self.hide_ai(value).text
        if isinstance(value, str):
            is_path = field_name == "path" and value.startswith("/")
            return (self.hide_path(value) if is_path else self.hide(value)).text
        if any(form in spelling for form in self._forms):
            return self._name("json", spelling)
        return value

    def second_check(self, text: str | Hidden) -> str:
        """The complete text, checked again just before it is saved, shown or sent."""
        text = text.text if isinstance(text, Hidden) else text
        if any(form in text for form in self._forms) or any(self._with_codes(text)):
            raise SecretFound("A secret was still visible, so the text was thrown away.")
        return text


def field_of(path: Sequence[str]) -> str:
    """The name that says what a value is, from the names of the fields that it is in."""
    secret_fields = [name for name in path if SECRET_FIELD_NAME.search(name)]
    return (secret_fields or [name for name in path if not name.isdigit()] or [""])[-1]


def names_a_secret(field_name: str, value: JsonValue) -> bool:
    """Whether this is the name in a pair such as `{"name": "Cookie", "value": "..."}`."""
    is_name = field_name.lower() in ("name", "key") and isinstance(value, str)
    return is_name and bool(SECRET_FIELD_NAME.search(value))


def fields(document: dict[str, JsonValue]) -> list[tuple[str, str, JsonValue]]:
    """Each key, the name that says what its value is, and the value."""
    is_pair = any(names_a_secret(key, value) for key, value in document.items())
    return [
        (key, "secret" if is_pair and key.lower() == "value" else key, value)
        for key, value in document.items()
    ]


def secret_shapes(text: str) -> list[Place]:
    """Where a text looks like a secret, whether or not the value is known."""
    found = [
        (*match.span(match.lastindex), False) for s in SECRET_SHAPES for match in s.finditer(text)
    ]
    for match in DOTTED_TEXT.finditer(text):  # a signed token (JWT) starts with `eyJ`
        token = match[0].find("eyJ")
        if token != -1 and match[0].count(".", token) >= 2:
            found.append((match.start() + token, match.end(), False))
    return found


def secret_blocks(text: str, json_ends: dict[int, int]) -> list[Place]:
    """The whole list or object in a secret field, such as `password: {value: ...}`.

    `json_ends` has the start and end of each one that is real JSON.
    """
    found, done = [], 0
    for match in OPENS_A_SECRET.finditer(text):
        start = match.end()
        if start >= done and (text[start] != IN_JSON or start in json_ends):
            done = json_ends.get(start) or end_of_block(text, start)
            found.append((start, done, False))
    return found


def end_of_block(text: str, start: int) -> int:
    """After its last bracket. If that is not certain, at the end of the last line that is in it."""
    opened, is_certain, indent = [], True, None
    for match in BRACKET.finditer(text, start):
        sign = match[0]
        if sign == "\n":
            indent = indent_of_line(text, start) if indent is None else indent
            if not goes_on(text, start, match.start(), indent):
                return match.start()
        elif sign in ('"', "'"):
            is_certain = False
        elif sign in ("[", "{"):
            opened.append(sign)
        elif is_certain and opened[-1] + sign in ("[]", "{}"):
            opened.pop()
            if not opened:
                return match.end()
    return len(text)


def is_new_record(text: str, start: int) -> bool:
    """Whether the line that starts here is surely no part of JSON in the lines before it."""
    if NEW_RECORD.match(text, start):
        return True
    if text[start : start + 1] != "{":
        return False
    line = REST_OF_LINE.match(text, start)
    is_whole = list(json_places(line[0], [])) == [(0, len(line[0].rstrip()))]
    return is_whole and not CLOSES.match(text, line.end())


def is_cut_off(text: str, start: int, position: int, is_inner: bool) -> bool:
    """Whether JSON just stops here, and has no other mistake."""
    match = CUT_OFF.match(text, position)
    return match is not None and (
        match.end() == len(text)
        or not is_inner
        and (end := text.find("\n", match.end())) != -1
        and is_new_record(text, end + 1)
    )


def end_of_lines(text: str, start: int) -> int:
    """The end of the last line that can be part of a block that nobody can read.

    A line break can be a mistake inside a secret. So the block goes on until all that was opened is
    closed, or until a line that surely starts something new.
    """
    indent = indent_of_line(text, start)
    for end, is_open in line_ends(text, start):
        if is_new_record(text, end + 1) or not is_open and not goes_on(text, start, end, indent):
            return end
    return len(text)


def line_ends(text: str, start: int) -> Iterator[tuple[int, bool]]:
    """The end of each line, and whether a bracket or a text in quotation marks is still open."""
    level, depth, is_in_a_text = None, 0, False
    for match in MARK_OR_BRACKET.finditer(text, start):
        slashes, sign = match.groups()
        if slashes is not None:  # a quotation mark
            left, count = len(slashes), 0
            while left % 2 and count != level:
                left, count = left // 2, count + 1
            level = count if level is None else level  # the first one says how often it is escaped
            is_in_a_text ^= left % 2 == 0
        elif sign == "\n":
            yield match.start(), is_in_a_text or depth > 0
        elif sign is not None and not is_in_a_text:
            depth = depth + 1 if sign in "[{" else max(depth - 1, 0)


def indent_of_line(text: str, position: int) -> int:
    return len(INDENT.match(text, text.rfind("\n", 0, position) + 1)[0])


def goes_on(text: str, start: int, end: int, indent: int) -> bool:
    """Whether a block goes on after the line that ends at `end`.

    It starts at `start`, in a line that has `indent` spaces before it.
    """
    line = text[max(start, text.rfind("\n", 0, end) + 1) : end].strip()
    next_line = INDENT.match(text, end + 1)
    return (
        text[next_line.end() : next_line.end() + 1] in ("]", "}")
        or len(next_line[0]) > indent
        or line.endswith((",", "[", "{", "(", ":"))
        and not line.startswith(("]", "}"))
    )


def json_places(text: str, mistakes: list[tuple[int, int]]) -> Iterator[tuple[int, int]]:
    """Where a list or object in a text is complete and correct JSON. It reads the text once.

    Adds to `mistakes` where JSON starts that cannot be read to its end, and where that is seen.
    """
    opened: list[tuple[str, int]] = []
    inside: list[tuple[int, int]] = []  # complete ones in one that is still open
    wanted, position = "", 0
    while True:
        if not opened:
            match = re.compile(r"[\[{]").search(text, position)
            if match is None:
                return
            opened, position = [(match[0], match.start())], match.end()
            wanted = "value or end" if match[0] == "[" else "key or end"
            continue
        match = JSON_TOKEN.match(text, position)
        string, other, sign = match.groups() if match else (None, None, None)
        if sign in ("[", "{") and wanted in ("value", "value or end"):
            opened.append((sign, match.start(3)))
            wanted = "value or end" if sign == "[" else "key or end"
        elif sign in ("]", "}") and (
            opened[-1][0] + sign in ("[]", "{}") and wanted.endswith("end")
        ):
            _, start = opened.pop()
            wanted = "comma or end"
            if opened:
                inside.append((start, match.end()))
            else:
                yield start, match.end()
        elif sign == "," and wanted == "comma or end":
            wanted = "key" if opened[-1][0] == "{" else "value"
        elif sign == ":" and wanted == "colon":
            wanted = "value"
        elif string is not None and wanted in ("key", "key or end"):
            wanted = "colon"
        elif (string or other) is not None and wanted in ("value", "value or end"):
            wanted = "comma or end"
        else:  # everything that is still open has a mistake in it
            yield from inside
            if LOOKS_LIKE_JSON.match(text, opened[0][1]):
                mistakes.append((opened[0][1], position))
            opened, inside = [], []
            continue
        position = match.end()


def inner_texts(
    text: str, is_inner: bool
) -> list[tuple[int, int, Literal["json", "escaped", "broken"]]]:
    """Each part of a text that is read alone, and where JSON has a mistake.

    A part is complete JSON or escaped text. A broken one can have parts in it. `is_inner` says
    that this text is itself a value in JSON, so a line break does not mean that it was cut off.
    """
    mistakes: list[tuple[int, int]] = []
    places = [(*place, "json") for place in json_places(text, mistakes)]
    broken = []
    for start, seen in mistakes:
        if (not broken or start >= broken[-1][1]) and not is_cut_off(text, start, seen, is_inner):
            broken.append((start, len(text) if is_inner else end_of_lines(text, start), "broken"))
    escaped = []
    position = number = done = 0
    while (mark := text.find('\\"', position)) != -1:
        while number < len(places) and places[number][1] <= mark:
            number += 1
        first, last = places[number][:2] if number < len(places) else (len(text), len(text))
        if first < mark:
            position = last  # it is in a text of this JSON
            continue
        for part in UP_TO_A_MARK.finditer(text, max(position, text.rfind("\n", 0, mark) + 1)):
            if part.end() > mark:
                break
        # JSON such as `[]` is part of the escaped text, but longer JSON starts after it.
        position = first if first < part.end() < last else part.end()
        escaped.append((part.start(), position, "escaped"))
        if position >= done and LINE_ENDS.match(text, position):
            _, is_open = next(line_ends(text, part.start()))
            if is_open:
                done = end_of_lines(text, part.start())
                broken.append((part.start(), done, "broken"))
        if IS_NOT_THE_END.match(text, position):
            broken.append((part.start(), REST_OF_LINE.match(text, position).end(), "broken"))
    joined, mark = [], -1
    for start, end, kind in sorted([*places, *escaped]):
        if joined and start < joined[-1][1]:
            continue
        if mark < end:  # the next quotation mark or line end, looked for only once
            mark = MARK_OR_LINE_END.search(text, end).start()
        if kind == "json" and mark > end and text[mark - 1 : mark + 1] == '\\"':
            kind = "escaped"
            broken.append((start, REST_OF_LINE.match(text, end).end(), "broken"))
        joined.append((start, end, kind))
    return joined + broken


def without_escapes(text: str) -> tuple[str, Sequence[int]]:
    """The text that is meant, and where each of its characters starts in the written one."""
    return replaced(text, ESCAPE, lambda m: chr(int(m[1], 16)) if m[1] else ESCAPED.get(m[2], m[2]))


def without_letter_codes(text: str) -> tuple[str, Sequence[int]]:
    return replaced(text, LETTER_CODE, lambda match: chr(int(match[1], 16)))


def replaced(
    text: str, pattern: re.Pattern, sign: Callable[[re.Match], str]
) -> tuple[str, Sequence[int]]:
    """The text with one sign for each match, and where each of its characters starts in `text`."""
    if "\\" not in text:
        return text, range(len(text) + 1)
    parts, at, position = [], [], 0
    for match in pattern.finditer(text):
        parts += [text[position : match.start()], sign(match)]
        at += [*range(position, match.start()), match.start()]
        position = match.end()
    at += range(position, len(text) + 1)
    return "".join([*parts, text[position:]]), at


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
        return {without_secrets(k): _checked_value(v, field) for k, field, v in fields(value)}
    if isinstance(value, list):
        return [_checked_value(item, field_name) for item in value]
    return without_secrets(value) if isinstance(value, str) else value


def without_secrets(text: str) -> str:
    # After a part that was left out comes something new, and not more of the damaged part.
    ends = [match.end() for match in LOOKS_LIKE_A_NAME.finditer(text) if is_left_out(match)]
    places = pairwise([0, *ends, len(text)])
    return "".join(_part_without_secrets(text[start:end]) for start, end in places)


def _part_without_secrets(text: str) -> str:
    # What was hidden before still has the shape of a secret, such as `Bearer [HIDDEN_1]`.
    names = places_of_names(text)
    parts, position = [], 0
    for start, end, _ in Hider([])._stretches(text, []):
        if end > position and not is_only_a_name(text, start, end, names):
            parts += [text[position : max(start, position)], LEFT_OUT]
            position = end
    return "".join([*parts, text[position:]])


def places_of_names(text: str) -> set[int]:
    """Every character of a name that stands for a hidden value."""
    return {
        place
        for match in LOOKS_LIKE_A_NAME.finditer(text)
        if not match[1].startswith("literal:")
        for place in range(*match.span())
    }


def is_only_a_name(text: str, start: int, end: int, names: Collection[int]) -> bool:
    """Also with the punctuation of a sentence after it, which has the shape of a secret too."""
    others = [text[place] for place in range(start, end) if place not in names]
    return len(others) < end - start and all(each in ".,;:!?)" for each in others)


def hidden_by_kind(texts: Iterable[str]) -> dict[str, int]:
    """How many different values are hidden in these texts. Each way of writing one counts once."""
    names = {
        match[1].partition(":")[0]
        for text in texts
        for match in LOOKS_LIKE_A_NAME.finditer(text)
        if not match[1].startswith("literal:")
    }
    kinds = {"customer IDs": "_ID", "credentials": "_TOKEN"}
    counts = {kind: sum(name.endswith(end) for name in names) for kind, end in kinds.items()}
    return counts | {"other values": len(names) - sum(counts.values())}


def has_hidden_value(hidden: str) -> bool:
    """Whether one of our names stands in this text for a hidden value."""
    return any(not match[1].startswith("literal:") for match in LOOKS_LIKE_A_NAME.finditer(hidden))


def has_a_part_left_out(hidden: str) -> bool:
    """Whether a part is missing because nobody can tell where a secret in it ends."""
    return any(is_left_out(match) for match in LOOKS_LIKE_A_NAME.finditer(hidden))


def is_left_out(name: re.Match) -> bool:
    return name[1].endswith(LEFT_OUT_PART) and not name[1].startswith("literal:")


def values_in_secret_fields(document: JsonValue, is_secret: bool = False) -> Iterator[str]:
    """Texts under a field name such as `api_key`. They can appear elsewhere under another name."""
    if isinstance(document, dict):
        for _, name, value in fields(document):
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

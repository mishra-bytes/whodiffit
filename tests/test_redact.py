"""Hiding secrets: docs/SECURITY.md section 4. All secrets here are made up."""

import base64
import itertools
import json
import os
import random
import re
import time
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from urllib.parse import quote

import pytest

from whodiffit.redact import (
    LEFT_OUT,
    LEFT_OUT_PART,
    LOOKS_LIKE_A_NAME,
    MOST_LEVELS,
    MOST_NAMES,
    Hidden,
    Hider,
    Known,
    SecretFound,
    UnsafeValue,
    check_saved,
    has_a_part_left_out,
    hidden_by_kind,
    values_in_secret_fields,
)

TOKEN = 'made-up/tok en"\u00f6-1'
KNOWN = [
    Known("cust-1001", "CUSTOMER_A_ID"),
    Known("7654321", "CUSTOMER_B_ID"),
    Known(TOKEN, "CUSTOMER_A_TOKEN", is_credential=True, user_name="shop"),
    Known("made-up-token-2", "CUSTOMER_B_TOKEN", is_credential=True),
]


@pytest.fixture
def hider():
    return Hider(KNOWN)


def undo(hider: Hider, hidden: str, spelling: dict[str, str] | None = None) -> str:
    """Put every value back. Only this test needs it. `spelling` keeps the names between calls."""
    spelling = {} if spelling is None else spelling
    new_names = itertools.islice(hider._names.items(), len(spelling), None)
    spelling.update({name: text for (_, text), name in new_names})

    def original(match):
        name = match[1]
        return f"[{name[8:]}]" if name.startswith("literal:") else spelling[name]

    return LOOKS_LIKE_A_NAME.sub(original, hidden)


def visible(hider: Hider, text: str) -> list[str]:
    return [form for form in hider._forms if form in text]


# --- Hiding can always be undone exactly, so two different texts never look the same

DIFFICULT = [
    Known("ab]/[ab", "CUSTOMER_A_TOKEN", is_credential=True),
    Known("[x]/[y]", "CUSTOMER_B_TOKEN", is_credential=True),
    Known("abcdef", "CUSTOMER_A_ID"),
]
PIECES = [
    "ab]/[ab",
    "]/[ab",
    "[x]/[y]",
    "[x]",
    "[CUSTOMER_A_ID]",
    "[literal:CUSTOMER_A_ID]",
    "abcdef",
    base64.b64encode(b"abcdef").decode(),
    quote("ab]/[ab", safe=""),
    "[HIDDEN_4]",
    "[",
    "literal:",
    "token=",
    "Bearer ",
]


def check_texts_starting_with(first: str, second: str) -> tuple[int, list[str]]:
    """Every text of two to five pieces, and random longer ones."""
    hider, spelling, wrong, count = Hider(DIFFICULT), {}, [], 0
    rng = random.Random(first + second)
    short = (rest for size in range(4) for rest in itertools.product(PIECES, repeat=size))
    longer = (rng.choices(PIECES, k=rng.randint(4, 8)) for _ in range(13_000))
    for rest in itertools.chain(short, longer):
        raw = first + second + "".join(rest)
        hidden = hider.hide(raw).text
        count += 1
        if undo(hider, hidden, spelling) != raw or visible(hider, hidden):
            wrong.append(raw)
    return count, wrong[:3]


def test_millions_of_difficult_texts_are_hidden_and_can_be_undone_exactly():
    starts = list(itertools.product(PIECES, repeat=2))
    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 1) - 2)) as pool:
        results = list(pool.map(check_texts_starting_with, *zip(*starts, strict=True)))
    assert [text for _, wrong in results for text in wrong] == []
    assert sum(count for count, _ in results) > 3_000_000


def test_different_json_values_stay_different(hider):
    seed = 2026
    print(f"seed {seed}")
    rng = random.Random(seed)
    leaves = ["cust-1001", "[CUSTOMER_A_ID]", "[HIDDEN_1]", TOKEN, "Bearer x", "x", "null", ""]
    leaves += [7654321, "7654321", 7654321.0, base64.b64encode(TOKEN.encode()).decode()]
    leaves += [None, 0, 1, False, True]
    keys = ["id", "token", "Authorization", "cust-1001", "[CUSTOMER_A_ID]"]

    def make(depth):
        kind = rng.random()
        if depth == 0 or kind < 0.5:
            return rng.choice(leaves)
        if kind < 0.75:
            return [make(depth - 1) for _ in range(rng.randint(0, 3))]
        return {key: make(depth - 1) for key in rng.sample(keys, rng.randint(0, 3))}

    seen = {}
    for _ in range(100_000):
        raw = json.dumps(make(3))
        hidden = hider.hide_json(json.loads(raw)).text
        assert seen.setdefault(hidden, raw) == raw
        assert visible(hider, hidden) == []
    assert len(seen) > 20_000


# --- The situations in SECURITY.md section 11


@pytest.mark.covers("SE-27")
def test_the_second_check_finds_what_the_first_step_missed(hider, monkeypatch):
    monkeypatch.setattr(Hider, "hide", lambda self, raw: Hidden(raw))
    for form in hider._forms:
        text = hider.hide(f"before {form} after")
        with pytest.raises(SecretFound) as error:
            hider.second_check(text)
        assert visible(hider, str(error.value)) == []


def test_the_second_check_accepts_text_that_was_hidden(hider):
    for form in hider._forms:
        hidden = hider.hide(f"before {form} after")
        assert hider.second_check(hidden) == hider.second_check(hidden.text) == hidden.text


@pytest.mark.covers("SE-28")
def test_a_credential_shorter_than_6_characters_is_refused():
    with pytest.raises(UnsafeValue) as error:
        Hider([Known("abc12", "CUSTOMER_A_TOKEN", is_credential=True)])
    assert "abc12" not in str(error.value)
    Hider([Known("abc123", "CUSTOMER_A_TOKEN", is_credential=True)])


@pytest.mark.covers("SE-29")
@pytest.mark.parametrize(
    "form",
    [
        TOKEN,
        json.dumps(TOKEN)[1:-1],
        json.dumps(TOKEN)[1:-1].replace("\\u00f6", "\\u00F6"),
        json.dumps(TOKEN, ensure_ascii=False)[1:-1],
        json.dumps(TOKEN)[1:-1].replace("/", "\\/"),
        quote(TOKEN, safe=""),
        quote(TOKEN),
        quote(TOKEN, safe="").replace("%20", "+"),
        "made-up%2ftok%20en%22%c3%b6-1",
        base64.b64encode(TOKEN.encode()).decode(),
        base64.urlsafe_b64encode(TOKEN.encode()).decode().rstrip("="),
        base64.b64encode(f"shop:{TOKEN}".encode()).decode(),
    ],
)
def test_a_known_value_inside_a_longer_text_is_fully_hidden(hider, form):
    raw = f"xx{form}yy"
    hidden = hider.hide(raw).text
    assert hidden.startswith("xx[CUSTOMER_A_TOKEN") and hidden.endswith("]yy")
    assert undo(hider, hidden) == raw
    assert form not in hidden


def test_a_known_number_is_hidden_in_json(hider):
    hidden = json.loads(hider.hide_json({"a": 7654321, "b": "7654321", "c": 176543210}).text)
    assert hidden["b"] == "[CUSTOMER_B_ID]"
    assert hidden["a"].startswith("[CUSTOMER_B_ID:form-")
    assert hidden["c"].startswith("[HIDDEN_")


@pytest.mark.covers("SE-30")
@pytest.mark.parametrize(
    "value",
    [
        "HIDDEN",
        "HIDDEN_1",
        "literal",
        "literal:literal:lit",
        "CUSTOMER_A",
        "TOKEN]",
        "form-2",
        "left-out",
        "[HIDDEN",
        "[HIDDEN_1:left",
        "[CUSTOMER_A_TOKEN:form",
        "_ID:form-31",
        "x[HIDDEN_7]y",
        "[literal:CUSTOMER_B_ID:form-2]",
    ],
)
@pytest.mark.parametrize("is_credential", [True, False])
def test_a_value_that_could_be_in_one_of_our_names_is_refused(value, is_credential):
    with pytest.raises(UnsafeValue) as error:
        Hider([Known(value, "CUSTOMER_A_TOKEN", is_credential)])
    assert value not in str(error.value)


@pytest.mark.covers("SE-31")
def test_plain_text_and_base64_get_two_names():
    hider = Hider([Known("abcdef", "CUSTOMER_A_TOKEN", is_credential=True)])
    assert hider.hide("abcdef").text == "[CUSTOMER_A_TOKEN]"
    assert hider.hide("YWJjZGVm").text == "[CUSTOMER_A_TOKEN:form-2]"


@pytest.mark.covers("SE-32")
def test_replies_that_differ_only_in_how_a_value_is_written_stay_different(hider):
    ways = [7654321, 7654321.0, "7654321", base64.b64encode(b"7654321").decode(), [7654321]]
    assert len({hider.hide_json({"id": way}).text for way in ways}) == len(ways)
    assert len({hider.hide(form).text for form in hider._forms}) == len(hider._forms)


@pytest.mark.covers("SE-34")
def test_no_part_of_two_overlapping_values_is_left():
    hider = Hider(
        [
            Known("abcdefgh", "CUSTOMER_A_TOKEN", is_credential=True),
            Known("efghijkl", "CUSTOMER_B_TOKEN", is_credential=True),
            Known("cdefghij", "CUSTOMER_A_ID"),
        ]
    )
    assert hider.hide("--abcdefghijkl--").text == "--[HIDDEN_1]--"
    assert hider.hide("--efghijkl--").text == "--[CUSTOMER_B_TOKEN]--"


@pytest.mark.covers("SE-35")
def test_real_text_that_looks_like_a_name_is_not_the_hidden_value(hider):
    assert hider.hide("cust-1001 [CUSTOMER_A_ID]").text == "[CUSTOMER_A_ID] [literal:CUSTOMER_A_ID]"
    assert hider.hide("[literal:HIDDEN_9]").text == "[literal:literal:HIDDEN_9]"
    assert hider.hide("[ERROR] [CUSTOMER]").text == "[ERROR] [CUSTOMER]"


@pytest.mark.covers("SE-36")
def test_two_values_get_two_names_and_one_value_keeps_its_name(hider):
    text = "cust-1001 password=first cust-1001 password=second password=first"
    assert hider.hide(text).text == (
        "[CUSTOMER_A_ID] password=[HIDDEN_1] [CUSTOMER_A_ID] password=[HIDDEN_2] "
        "password=[HIDDEN_1]"
    )
    assert json.loads(hider.hide_json({"password": "second"}).text) == {"password": "[HIDDEN_2]"}


@pytest.mark.covers("SE-37")
def test_hidden_text_is_never_hidden_again(hider):
    once = hider.hide("cust-1001 [CUSTOMER_A_ID] token=abc")
    assert hider.hide(once) == once


# --- Secrets that nobody listed


@pytest.mark.parametrize(
    ("raw", "hidden"),
    [
        ("Authorization: Bearer abc.def", "Authorization: Bearer [HIDDEN_1]"),
        ("authorization=Basic c2hvcDp4", "authorization=Basic [HIDDEN_1]"),
        ("Authorization: ApiKey k-1 more\nnext line", "Authorization: [HIDDEN_1]\nnext line"),
        ("> authorization: SSWS 00aB", "> authorization: [HIDDEN_1]"),
        ('Authorization: Digest username="a", response="b"', "Authorization: [HIDDEN_1]"),
        ("Authorization: AWS4-HMAC-SHA256 Credential=a, Signature=b", "Authorization: [HIDDEN_1]"),
        ("authorization=abc status=403", "authorization=[HIDDEN_1]"),
        ("password=true-horse, n=1", "password=[HIDDEN_1], n=1"),
        ("token: null.abc", "token: [HIDDEN_1]"),
        ("password: true, token=none", "password: true, token=none"),
        ("Authorization: none for this request", "Authorization: none for this request"),
        ("sent (token=null). password: none.", "sent (token=null). password: none."),
        ("<token=null> password: none.x", "<token=null> password: [HIDDEN_1]"),
        ("form={'password': b'abc-1', 'n': b'2'}", "form={'password': b'[HIDDEN_1]', 'n': b'2'}"),
        ("{'Authorization': b'ApiKey k-1'}", "{'Authorization': b'[HIDDEN_1]'}"),
        ('password=u"a b"', 'password=u"[HIDDEN_1]"'),
        (
            "[(b'host', b'a'), (b'cookie', b'sid=1; b=2'), ('Authorization', 'ApiKey k')]",
            "[(b'host', b'a'), (b'cookie', b'[HIDDEN_1]'), ('Authorization', '[HIDDEN_2]')]",
        ),
        (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----\n\nlQOY\n-----END PGP PRIVATE KEY BLOCK-----\nx",
            "[HIDDEN_1]\nx",
        ),
        ("a:\n  password: |\n    abc\n\n    d e\n  n: 1", "a:\n  password: |\n[HIDDEN_1]\n  n: 1"),
        ("- token: >-\n    abc\nb: 1", "- token: >-\n[HIDDEN_1]\nb: 1"),
        ("Set-Cookie: a=b; Path=/\nnext line", "Set-Cookie: [HIDDEN_1]\nnext line"),
        ('{"cookie": "a=b; c=d", "status": 403}', '{"cookie": "[HIDDEN_1]", "status": 403}'),
        ('{"api_key": "two words", "n": 1}', '{"api_key": "[HIDDEN_1]", "n": 1}'),
        ('"password":"a\\"b c",', '"password":"[HIDDEN_1]",'),
        (r"{\"token\":\"abc\"}", r"{\"token\":\"[HIDDEN_1]\"}"),
        ("/orders?access_token=abc&page=2", "/orders?access_token=[HIDDEN_1]&page=2"),
        ("curl with bearer abc123, then", "curl with bearer [HIDDEN_1], then"),
        ("sent eyJhbGci.eyJzdWI.c2ln now", "sent [HIDDEN_1] now"),
        ("x%20eyJhbGci.eyJzdWI.c2ln", "x%20[HIDDEN_1]"),
        (
            "-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY----- end",
            "[HIDDEN_1] end",
        ),
        ("-----BEGIN PRIVATE KEY-----\ncut off", "[HIDDEN_1]"),
        ("token: null, api.example.com 1.2.3", "token: null, api.example.com 1.2.3"),
        ("403 permission_missing for order 17", "403 permission_missing for order 17"),
    ],
)
def test_secrets_in_a_text_are_found_by_field_name_and_shape(raw, hidden):
    assert Hider([]).hide(raw).text == hidden


def test_secrets_in_json_are_found_by_field_name():
    raw = {
        "headers": {"Authorization": "Bearer abc", "X-Api-Key": "k1", "Accept": "json"},
        "user": {"Password": 1234, "refresh_token": ["a", "b"], "secret": None, "token": ""},
        "has_token": True,
    }
    assert json.loads(Hider([]).hide_json(raw).text) == {
        "headers": {
            "Authorization": "Bearer [HIDDEN_1]",
            "X-Api-Key": "[HIDDEN_2]",
            "Accept": "json",
        },
        "user": {
            "Password": "[HIDDEN_3]",
            "refresh_token": "[HIDDEN_4]",
            "secret": None,
            "token": "",
        },
        "has_token": True,
    }


def test_each_place_of_a_known_value_in_an_address_is_hidden():
    """Also if one place starts inside the one before it. Together they are another value."""
    hidden = Hider([Known("ab-ab-")]).hide("/x?q=ab%2Dab%2Dab%2D&n=1").text
    assert hidden == "/x?q=[HIDDEN_2]&n=1"


@pytest.mark.parametrize("value", ["Ab3&Cd<5ef>gh", "qwer-1234-tyui", 'a/b"c&d\\e', "ab😀cd&e"])
@pytest.mark.parametrize("backslashes", [1, 3, 7])
@pytest.mark.parametrize("near", ["", ' "token_type": "x"'])
def test_a_known_value_is_found_however_its_letters_are_written_as_codes(value, backslashes, near):
    """Many programs write `&` and `<` in JSON as a code, and any character can be one."""
    hider = Hider([Known(value, "CUSTOMER_A_TOKEN", is_credential=True)])
    units = [
        int.from_bytes(value.encode("utf-16-be")[place : place + 2])
        for place in range(0, len(value.encode("utf-16-be")), 2)
    ]
    sign = "\\" * backslashes
    all_codes = "".join(f"{sign}u{unit:04x}" for unit in units)
    some = "".join(
        chr(unit) if chr(unit).isalnum() and unit < 128 else f"{sign}u{unit:04X}" for unit in units
    )
    for written in (all_codes, some):
        raw = f"INFO got {written} back{near}"
        hidden = hider.hide_lines(raw).text
        assert hidden.startswith("INFO got [HIDDEN_") and "back" in hidden
        assert written not in hidden and hider.second_check(hidden)
        with pytest.raises(SecretFound):
            hider.second_check(raw)


@pytest.mark.parametrize(
    "value",
    [
        'orchid-"made-732',
        "orchid-\\made-732",
        '"made-orchid"',
        'or\\"chid\\made\\',
        'a/"b\\\\cd/ef"',
    ],
)
@pytest.mark.parametrize("times", [1, 2, 3, 4])
@pytest.mark.parametrize("around", [("msg ", " here"), ("", ""), ("x='", "'"), ("sent ", ", ok")])
def test_a_password_is_hidden_however_often_it_was_escaped(value, times, around):
    """As in JSON inside JSON in a plain line of a log. Nothing else there has a code in it."""
    known = Known(value, "CUSTOMER_A_TOKEN", is_credential=True)
    written = value
    for _ in range(times):
        written = json.dumps(written)[1:-1]
    raw = written.join(around)
    hidden = Hider([known]).hide(raw).text
    assert re.fullmatch(r"[^\[]*\[[\w:-]+\][^\[]*", hidden)
    assert not re.search("made|orchid|chid|732|cd|ef", hidden)
    with pytest.raises(SecretFound):
        Hider([known]).second_check(raw)


@pytest.mark.parametrize("name", ["name", "key", "Name"])
@pytest.mark.parametrize("in_order", [True, False])
def test_a_value_beside_the_name_of_a_secret_field_is_hidden(name, in_order):
    """Such as the headers in a file that a browser saved."""

    def pair(field, value):
        both = {name: field, "value" if name != "Name" else "Value": value}
        return both if in_order else dict(reversed(both.items()))

    headers = [
        pair("Authorization", "ApiKey abc-1"), pair("Set-Cookie", "sid=abc-2"),
        pair("api_key", {"id": ["abc-3"]}), pair("password", 123456), pair("Accept", "json"),
        pair("token", None),
    ]  # fmt: skip
    hider = Hider([])
    for hidden in (hider.hide_json(headers).text, hider.hide(json.dumps(headers)).text,
                   hider.hide(f"got {json.dumps(headers)} back").text):  # fmt: skip
        assert "abc-" not in hidden and "123456" not in hidden
        assert '"json"' in hidden and "null" in hidden and '"Set-Cookie"' in hidden
        assert hidden.count("HIDDEN_") == 4
    checked = check_saved(Hidden(json.dumps(headers)))
    assert "abc-" not in checked and "123456" not in checked and '"json"' in checked
    assert {"ApiKey abc-1", "sid=abc-2", "abc-3"} & set(
        values_in_secret_fields({"settings": headers})
    ) == {"ApiKey abc-1", "sid=abc-2"}


def test_a_short_id_is_hidden_only_in_its_own_field():
    hider = Hider([Known("42", "CUSTOMER_A_ID", fields=frozenset({"customer"}))])
    raw = {"customer": "42", "count": "42", "text": "42 orders", "list": [{"customer": 42}]}
    assert json.loads(hider.hide_json(raw).text) == {
        "customer": "[CUSTOMER_A_ID]",
        "count": "42",
        "text": "42 orders",
        "list": [{"customer": "[CUSTOMER_A_ID:form-2]"}],
    }
    hider.second_check("42")


def test_a_short_id_is_hidden_as_a_whole_part_of_the_path_of_an_address():
    hider = Hider([Known("42", "CUSTOMER_A_ID", fields=frozenset({"customer"}))])
    shown = hider.hide_path("/v1/customers/42/orders/420/42").text
    assert shown == "/v1/customers/[CUSTOMER_A_ID]/orders/420/[CUSTOMER_A_ID]"


def test_the_same_value_listed_twice_keeps_its_first_name():
    hider = Hider([Known("shared-id", "CUSTOMER_A_ID"), Known("shared-id", "CUSTOMER_B_ID")])
    assert hider.hide("shared-id").text == "[CUSTOMER_A_ID]"


@pytest.mark.parametrize("role", ["CUSTOMER_A_ID", "CUSTOMER_C_ID"])
def test_two_values_cannot_share_a_role_and_an_unknown_role_is_refused(role):
    with pytest.raises(UnsafeValue):
        Hider([Known("cust-1001", "CUSTOMER_A_ID"), Known("cust-1002", role)])


# --- Limits, and what an error or a crash report could show


@pytest.mark.parametrize(
    "piece",
    ["a", "eyJ", "eyJ.", "token", 'token="', "token= ", "token   ", "-----BEGIN ", "[literal:",
     "-----BEGIN PRIVATE KEY-----", "token\\\\", "bearer ", "cookie", "token='\\", "a.", "cookie=",
     "made-up/", " ", "\\"],
)  # fmt: skip
def test_hostile_text_does_not_take_long(hider, piece):
    # A pattern that starts again at every letter needs minutes here, not milliseconds.
    text = (piece * 400_000)[:400_000]
    started = time.monotonic()
    hider.hide(text)
    assert time.monotonic() - started < 5


def test_the_number_of_names_has_a_limit(hider):
    hider._numbered = MOST_NAMES - 1
    assert hider.hide("password=a").text == f"password=[HIDDEN_{MOST_NAMES}]"
    with pytest.raises(UnsafeValue):
        hider.hide("password=b")


def test_a_known_value_is_not_in_its_own_description(hider):
    assert TOKEN not in repr(KNOWN) and "made-up-token-2" not in repr(KNOWN)
    assert visible(hider, repr(hider)) == []


def test_values_in_secret_fields_are_found_for_hiding_elsewhere():
    document = {
        "api_key": "made-up-key",
        "nested": [{"Authorization": "Bearer made-up-token", "note": "kept text"}],
        "password": {"old": ["made-up-old"], "short": "12345", "number": 1234567},
        "token": "{customer}",
        "tokens_left": "many of them",
    }
    assert list(values_in_secret_fields(document)) == [
        "made-up-key",
        "made-up-token",
        "made-up-old",
    ]


# --- Saved text, shown by a command that does not know the credentials

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.made-up-signature"


@pytest.mark.parametrize(
    ("saved", "shown"),
    [
        ('{"token": "abc"}', {"token": LEFT_OUT}),
        ('{"a": [{"api_key": 12345}]}', {"a": [{"api_key": LEFT_OUT}]}),
        ('{"password": {"new": "abc"}}', {"password": LEFT_OUT}),
        ('{"authorization": "Bearer abc"}', {"authorization": LEFT_OUT}),
        ('{"token": "[literal:HIDDEN_1]"}', {"token": LEFT_OUT}),
        ('{"token": "[HIDDEN_1] and abc"}', {"token": LEFT_OUT}),
        (f'{{"note": "it was {JWT}, twice"}}', {"note": f"it was {LEFT_OUT}, twice"}),
        ('{"note": "Bearer [HIDDEN_1]x"}', {"note": f"Bearer {LEFT_OUT}"}),
        ('{"token=abc": 1}', {f"token={LEFT_OUT}": 1}),
    ],
)
def test_saved_text_that_looks_like_a_secret_is_left_out(saved, shown):
    assert json.loads(check_saved(Hidden(saved))) == shown


@pytest.mark.parametrize(
    "document",
    [
        {"headers": {"authorization": "Bearer [CUSTOMER_B_TOKEN]", "cookie": "[HIDDEN_12]"}},
        {"authorization": "Basic [CUSTOMER_B_TOKEN:form-9]", "token": None, "secret": ""},
        {"path": "/v1/customers/[CUSTOMER_B_ID]/settings", "note": "Bearer [HIDDEN_1], [HIDDEN_2]"},
        {"note": "token: [HIDDEN_1]\nCookie: [HIDDEN_2]", "value": 7, "text": "[literal:HIDDEN_1]"},
    ],
)
def test_the_names_of_hidden_values_stay_in_saved_text(document):
    assert json.loads(check_saved(Hidden(json.dumps(document)))) == document


def test_saved_text_is_checked_with_the_name_of_its_field():
    assert json.loads(check_saved(Hidden('"abc"'), ("settings", "api_key"))) == LEFT_OUT
    assert check_saved(Hidden('"abc"'), ("settings", "region")) == '"abc"'
    assert check_saved(Hidden("password=abc and more")) == f"password={LEFT_OUT} and more"


def test_a_harmless_word_in_a_secret_place_is_hidden_too():
    """Nobody can tell whether `expired` is a status or a password, so there is no exception."""
    hider = Hider([])
    for text in ("token: expired", "password=invalid", "Bearer missing"):
        assert text.split()[-1].split("=")[-1] not in hider.hide(text).text
    assert "expired" not in hider.hide_json({"token": "expired"}).text


SECRETS = ["made-up-first", "made-up-second", "12345678"]


@pytest.mark.parametrize(
    "text",
    [
        '{"password": {"value": "made-up-first"}, "after": "kept"}',
        '{"api_key": ["made-up-first", "made-up-second"], "after": "kept"}',
        '{"password":\n  "made-up-first", "after": "kept"}',
        '{"password"\n:\n 12345678, "after": "kept"}',
        '10:00 INFO sent {"credentials": {"a": [{"b": "made-up-first"}]}} "after": "kept"',
        '{"token": {"note": "a } in a text", "value": "made-up-first"}, "after": "kept"}',
        '{"token": {"note": "a \\" } in a text", "value": "made-up-first"}, "after": "kept"}',
        '{"token": {"value": "made-up-first\n10:01 the line was cut off, and "after" is kept',
        '{"token": [{"value": "made-up-first"}\n10:01 the line was cut off, and "after" is kept',
        '"after": "kept"\n{"token": {\n  "value": "made-up-first",\n  "more": "made-up-second"\n',
        r'"after": "kept" {\"token\": {\"value\": \"made-up-first\"}}',
        "after, kept: secret = {'value': 'made-up-first'}",
        '{"password":\n  {"value": "made-up-first"}, "after": "kept"}',
        "token: {a ] b, made-up-first}, after, kept",
    ],
)
def test_a_secret_field_in_a_text_hides_everything_in_it(text):
    hidden = Hider([]).hide(text).text
    assert not [secret for secret in SECRETS if secret in hidden]
    assert "after" in hidden and "kept" in hidden


# --- JSON inside other text. Every secret here is unknown to the program.

SECRET_NAMES = ["password", "api_key", "x-token", "Authorization", "cookie", "credentials"]
OTHER_NAMES = ["note", "id", "[", "}", "a'b", 'a"b', "token_count", "\u00e9"]
INSIDE = ["", " }", "]", "'", '"', "\\", "\n", " two words", ", x", "\u00e9", "; b=c", "\\n", "','",
          '": "', '{"a": 1}']  # fmt: skip


def nested(chance: random.Random) -> tuple[dict, list[str], list[str]]:
    """A document, the beginnings and ends of its secret texts, and those of its other texts."""
    secret, other = [], []

    def value(depth, is_secret):
        kind = chance.choice(["text", "text", "word", "list", "object"] if depth < 4 else ["text"])
        if kind == "list":
            return [value(depth + 1, is_secret) for _ in range(chance.randrange(4))]
        if kind == "object":
            names = chance.sample(SECRET_NAMES + OTHER_NAMES, 3)
            return {name: value(depth + 1, is_secret or name in SECRET_NAMES) for name in names}
        if kind == "word":
            return chance.choice([None, True, 17, 2.5])
        words = secret if is_secret else other
        start, end = (
            f"made{len(secret):03d}up{len(other):03d}a",
            f"made{len(secret):03d}up{len(other):03d}z",
        )
        words += [start, end]
        scheme = chance.choice(["", "Bearer "]) if is_secret else ""
        return scheme + start + chance.choice(INSIDE) + end

    document = {"note": value(0, False), "password": value(0, True), "after": value(4, False)}
    return document, secret, other


def in_a_log(document):
    return f"10:00 INFO sent {json.dumps(document)} done"


def on_several_lines(document):
    return f"10:00 INFO sent {json.dumps(document, indent=2, ensure_ascii=False)} done"


def as_text_in_json(document):
    return in_a_log({"body": json.dumps(document), "n": 1})


def as_text_in_text_in_json(document):
    return in_a_log({"body": json.dumps({"more": json.dumps(document, indent=2)})})


def without_the_json_around(document):
    return f"sent {json.dumps(json.dumps(document))[1:-1]}\ndone"


WAYS = [
    in_a_log,
    on_several_lines,
    as_text_in_json,
    as_text_in_text_in_json,
    without_the_json_around,
]


@pytest.mark.parametrize("way", WAYS)
def test_json_in_a_text_hides_its_secrets_and_nothing_else(way):
    for seed in range(150):
        document, secret, other = nested(random.Random(seed))
        text, hider = way(document), Hider([])
        reply = {"status": 500, "body": text}
        with_codes = hider.hide(with_codes_in_names(text)).text
        for hidden in (with_codes, hider.hide_lines(text).text, hider.hide_json(reply).text):
            assert [word for word in secret if word in hidden] == [], text
            assert [word for word in other if word not in hidden] == [], text
        assert hider.hide_lines(text).text.count("\n") == text.count("\n")
        assert LEFT_OUT_PART not in hidden


def cut_off(chance, text):
    return text[: chance.randrange(len(text))]


def with_one_sign_missing(chance, text):
    place = chance.choice([place for place, sign in enumerate(text) if sign in '{}[],:"\\'])
    return text[:place] + text[place + 1 :]


def with_commas_at_the_end(chance, text):
    return text.replace("}", ",}")


def with_line_breaks_in_texts(chance, text):
    return text.replace("\\n", "\n", chance.choice([1, 99]))


def with_a_comma_missing_at_a_line_end(chance, text):
    lines = [line.lstrip() for line in text.split("\n")]
    places = [place for place, line in enumerate(lines) if line.endswith(",")]
    if places:
        place = chance.choice(places)
        lines[place] = lines[place][:-1]
    return "\n".join(lines)


def with_codes_in_names_and_one_sign_missing(chance, text):
    return with_codes_in_names(with_one_sign_missing(chance, text))


def with_codes_in_names(text):
    names = r'(\\*)"([pac])(assword|pi_key|ookie|redentials)'
    return re.sub(names, lambda m: f'{m[1]}"{m[1]}\\u{ord(m[2]):04x}{m[3]}', text)


DAMAGES = [
    cut_off, with_one_sign_missing, with_commas_at_the_end, with_line_breaks_in_texts,
    with_a_comma_missing_at_a_line_end, with_codes_in_names_and_one_sign_missing,
]  # fmt: skip


@pytest.mark.parametrize("damage", DAMAGES)
@pytest.mark.parametrize("way", WAYS)
def test_damaged_json_in_a_text_shows_no_secret(way, damage):
    left_out = 0
    for seed in range(300):
        chance = random.Random(seed)
        document, secret, _ = nested(chance)
        text, hider = damage(chance, way(document)), Hider([])
        hidden = hider.hide(text).text
        assert [word for word in secret if word in hidden] == [], text
        assert undo(hider, hidden) == text
        assert LEFT_OUT not in check_saved(Hidden(hidden))  # it is all hidden already
        left_out += has_a_part_left_out(hidden)
        lines = hider.hide_lines(text).text
        assert lines.count("\n") == text.count("\n")
        assert has_a_part_left_out(lines) == has_a_part_left_out(hidden)
    # After a clean cut, all that is left can still be read.
    if damage in (cut_off, with_one_sign_missing, with_commas_at_the_end):
        assert left_out == 0 if damage is cut_off else left_out > 100


@pytest.mark.parametrize(
    "text",
    [
        '{"password":"made-up-first\nmade-up-second"}\n10:01 kept',
        '{"password": {"k":"made-up-first"\n"v":"made-up-second"}}\n10:01 kept',
        '{"password":\n "made-up-first\nmade-up-second\n10:01 kept',
        '{"password": "a } b\nmade-up-second"}\n10:01 kept',
        '{"password": [{"k":"made-up-first"}\n{"v":"made-up-second"}\n]}\n10:01 kept',
        r"10:00 {\"password\":\"made-up-first" + "\n" + r"made-up-second\"}" + "\n10:01 kept",
        '10:00 {"body": "{\\"password\\":\\"a\nmade-up-second\\"}"}\n10:01 kept',
        # Without the first line of this JSON, and with a bracket missing
        r"\"password\": \"a" + "\n" + r"made-up-second\"" + "\n10:01 kept",
        r"}, \"password\": [" + "\n" + r"\"made-up-first\"" + "\n10:01 kept",
        '{"password": "a", "b"],\n"made-up-second"]}\n10:01 kept',
        r'{"p\u0061ssword":"made-up-first",' + "\n10:01 kept",
        r'{"p\u0061ssword": {"a": "b"x, "c": "made-up-first' + "\n10:01 kept",
        r'{"b": "{\"p\\u0061ssword\": \"made-up-first' + "\n10:01 kept",
    ],
)
def test_a_secret_can_go_on_after_a_line_break_or_have_codes_in_its_name(text):
    hider = Hider([])
    hidden = hider.hide(text).text
    assert not [secret for secret in SECRETS if secret in hidden], hidden
    assert hidden.endswith("\n10:01 kept") and undo(hider, hidden) == text


@pytest.mark.parametrize("next_line", [
    "2026-12-28 10:01 kept", "[10:01:02] kept", "INFO kept", "Dec 28 10:01 kept",
    '{"after": "kept"}',
])  # fmt: skip
def test_a_line_that_was_cut_off_does_not_hide_the_next_record(next_line):
    hidden = Hider([]).hide('{"token": {"value": "made-up-first\n' + next_line).text
    assert "made-up" not in hidden and hidden.endswith("\n" + next_line)


@pytest.mark.parametrize(
    ("raw", "hidden"),
    [
        # Only the rest after the first secret field is left out, and only of the damaged part.
        (
            '1 {"region": "eu", "password": "a"b", "x": 1} end\n10:02 region=us',
            '1 {"region": "eu", "password"[HIDDEN_1:left-out]\n10:02 region=us',
        ),
        ('{"region": <nil>, "id": "17"} end', '{"region": <nil>, "id": "17"} end'),
        (
            '{"region": <nil>, "a": {"token": "b"}} end',
            '{"region": <nil>, "a": {"token": "[HIDDEN_1]"}} end',
        ),
        ('["a" {"password": "b"}] end', '["a" {"password": "[HIDDEN_1]"}] end'),
        (
            r'{"x": <nil>, "a": {"token": "b"}, "c": \"d\"} end',
            r'{"x": <nil>, "a": {"token": "[HIDDEN_1]"}, "c": \"d\"} end',
        ),
        (
            r'{"x": <nil>, "c": \"d\" {"token": "b"}} end',
            r'{"x": <nil>, "c": \"d\" {"token": "[HIDDEN_1]"}} end',
        ),
        (r'{"p\u0061ssword": "b", "x": 1}', r'{"p\u0061ssword": "[HIDDEN_1]", "x": 1}'),
        (
            '{"a": {"token": "b"}, "c": <nil>, "id": 1}',
            '{"a": {"token": "[HIDDEN_1]"}, "c": <nil>, "id": 1}',
        ),
        ('{"cookie": 2.5, "id": "cut', '{"cookie": [HIDDEN_1], "id": "cut'),
        # The lines that belong to it, with and without spaces before them
        ('{"password": ["a"x,\n"b",\n"c"\n]}\nend', '{"password"[HIDDEN_1:left-out]\nend'),
        ('token: {\n  a: "b\n},\nid: 1', "token: [HIDDEN_1]\nid: 1"),
        (r'say \"hi\" {"token": "b", "id": 1}', r'say \"hi\" {"token": "[HIDDEN_1]", "id": 1}'),
        # A backslash is missing in a text inside JSON, and what is before it is correct JSON.
        (
            r'{"x": "{\"password\": {\"a\": \"b\", "}\": \"c\"}}"}',
            r'{"x": "{\"password\"[HIDDEN_1:left-out]',
        ),
        ("token:\0 } end", "token:\0 } end"),
        ("[HIDDEN_7:left-out]", "[literal:HIDDEN_7:left-out]"),
    ],
)  # fmt: skip
def test_what_is_left_out_of_damaged_json(raw, hidden):
    assert Hider([]).hide(raw).text == hidden


def test_only_our_own_name_says_that_a_part_is_left_out():
    assert not has_a_part_left_out(Hider([]).hide("[HIDDEN_7:left-out]").text)
    known = Known('password"made-up', "CUSTOMER_A_TOKEN", is_credential=True)
    hidden = Hider([known]).hide('{"password"made-up, "id": 1}').text  # both start together
    assert has_a_part_left_out(hidden) and "id" not in hidden


def test_json_inside_too_many_texts_is_left_out_as_a_whole():
    text = "password=made-up"
    for level in range(1, MOST_LEVELS + 3):
        text = json.dumps({"a": text})
        hidden = Hider([]).hide(text).text
        assert "made-up" not in hidden
        assert has_a_part_left_out(hidden) == (level >= MOST_LEVELS)


def test_an_object_in_a_secret_field_has_one_name_in_any_order():
    raw = {"first": {"token": {"a": 1, "b": 2}}, "second": {"token": {"b": 2, "a": 1}}}
    hidden = json.loads(Hider([]).hide_json(raw).text)
    assert hidden["first"] == hidden["second"] == {"token": "[HIDDEN_1]"}


@pytest.mark.parametrize(
    ("value", "written"),
    [
        ("Xy8~Qmadeup.value_1", "Xy8%7EQmadeup.value_1"),  # as Java and browsers do in forms
        ("jane doe@example.com", "jane%20doe@example.com"),  # in the path of an address
        ("made up!value/x", "made%20up!value%2fx"),  # as JavaScript does
        ("made up!value/x", "made+up!value/x"),
        ("k\u00fcnde one@x", "k%c3%BCnde%20one@x"),
    ],
)
def test_a_known_value_is_found_however_an_address_writes_it(value, written):
    hider = Hider([Known(value, is_credential=True)])
    hidden = hider.hide(f"GET /x?v={written}&n=1").text
    assert re.fullmatch(r"GET /x\?v=\[HIDDEN_[\d:form-]+\]&n=1", hidden)
    assert undo(hider, hidden) == f"GET /x?v={written}&n=1"
    with pytest.raises(SecretFound):
        hider.second_check(f"x{written}")


# --- The same letters in the two forms of Unicode


@pytest.mark.parametrize("listed_as", ["NFC", "NFD"])
def test_a_value_with_accents_is_hidden_in_both_forms_and_each_has_its_own_name(listed_as):
    both = [unicodedata.normalize(form, "caf\u00e9-kunde-\u00fc1") for form in ("NFC", "NFD")]
    listed = unicodedata.normalize(listed_as, both[0])
    for known in (
        Known(listed, "CUSTOMER_A_ID"),
        Known(listed, "CUSTOMER_A_TOKEN", is_credential=True, user_name="shop"),
    ):
        hider = Hider([known])
        assert hider.hide(listed).text == f"[{known.role}]"
        ways = [way for form in both for way in (
            form, json.dumps(form)[1:-1], quote(form), quote(form).lower(),
            base64.b64encode(form.encode()).decode(),
        )]  # fmt: skip
        hidden = [hider.hide(way).text for way in ways]
        assert len(set(hidden)) == len(ways)
        for way, name in zip(ways, hidden, strict=True):
            assert name.startswith(f"[{known.role}") and undo(hider, name) == way
        assert hider.hide_json({"id": both[0]}) != hider.hide_json({"id": both[1]})
        with pytest.raises(SecretFound):
            hider.second_check(f"x{both[0]}")
        with pytest.raises(SecretFound):
            hider.second_check(f"x{both[1]}")


@pytest.mark.parametrize("listed_as", ["NFC", "NFD"])
def test_a_short_id_with_accents_is_hidden_in_both_forms(listed_as):
    both = [unicodedata.normalize(form, "k\u00fc1") for form in ("NFC", "NFD")]
    listed = unicodedata.normalize(listed_as, both[0])
    hider = Hider([Known(listed, "CUSTOMER_A_ID", fields=frozenset({"customer"}))])
    for hide in (lambda form: hider.hide_json({"customer": form}).text,
                 lambda form: hider.hide(f"customer={form}").text,
                 lambda form: hider.hide_path(f"/v1/{form}/orders").text):  # fmt: skip
        names = [LOOKS_LIKE_A_NAME.search(hide(form))[1] for form in both]
        assert names[0] != names[1] and "CUSTOMER_A_ID" in names


def test_many_lines_after_a_long_one_are_read_in_a_short_time():
    begin = time.monotonic()
    Hider([]).hide_lines("x" * 1_000_000 + ' "token": {' + ",\n" * 500_000)
    assert time.monotonic() - begin < 10


def test_a_short_id_is_hidden_in_its_own_field_of_a_text():
    hider = Hider([Known("42", "CUSTOMER_A_ID", fields=frozenset({"customer_id"}))])
    for text in (
        '{"customer_id": "42", "n": 42}', '{"customer_id": 42, "n": 42}', "customer_id=42 n=42",
        "'customer_id':'42', n: 42", r'{\"customer_id\": \"42\"} 42', '"customer_id":\n "42", 42',
        '{"customer_id": ["41", "42"], "n": 42}', "customer_id: 42. Page 42",
    ):  # fmt: skip
        hidden = hider.hide(text).text
        assert "[CUSTOMER_A_ID" in hidden and hidden.count("42") == 1, hidden
    for text in ("old_customer_id=42", "customer_id=421", "customer_id=42.5", "customer_id=42-a",
                 "customer_id=142", "customer_id=1-42"):  # fmt: skip
        assert hider.hide(text).text == text


@pytest.mark.parametrize(
    "piece",
    ['"token": {', "token:[", '"', '\\"', "[", "]", "customer_id: [", "password\n", "token:",
     '{\\"', '{\\"a\\":', '{"a":', "[1,", '{"cookie":null}', '{"a":"\\\\"} ', 'password=\\"a',
     "token: {,\n", '["', '["" ', "\\", 'x \\"[\n', '{"password": "a\n', '{"a": 1}\n'],
)  # fmt: skip
def test_a_text_of_many_signs_is_read_in_a_short_time(piece):
    hider = Hider([Known("42", "CUSTOMER_A_ID", fields=frozenset({"customer_id"}))])
    begin = time.monotonic()
    hider.hide_lines("token: { " + piece * (2_000_000 // len(piece)))
    assert time.monotonic() - begin < 10


@pytest.mark.parametrize("start", ['{"token_type":"x","points":[', "token=abc "])
@pytest.mark.parametrize("piece", ["[1,2],", "[]", '{"a":1} ', "\\u0061", "\\\\", "(b'cookie', "])
def test_a_line_of_many_small_parts_is_read_in_a_short_time(start, piece):
    hider = Hider([Known("a&b/c-d", "CUSTOMER_A_TOKEN", is_credential=True)])
    begin = time.monotonic()
    hider.hide_lines(start + piece * (1_000_000 // len(piece)))
    assert time.monotonic() - begin < 5


# --- What the AI writes (docs/SECURITY.md section 4.3)


@pytest.mark.parametrize(
    ("written", "hidden"),
    [
        ("[CUSTOMER_A_TOKEN] is old", "[CUSTOMER_A_TOKEN] is old"),
        ("Bearer [HIDDEN_7]", "Bearer [HIDDEN_7]"),
        ("password=[HIDDEN_7] and token: [HIDDEN_8]", "password=[HIDDEN_7] and token: [HIDDEN_8]"),
        ("[literal:HIDDEN_7]", "[literal:HIDDEN_7]"),
        ("made-up-token-1 [CUSTOMER_A_TOKEN]", "[CUSTOMER_A_TOKEN] [CUSTOMER_A_TOKEN]"),
        ("Cookie: [HIDDEN_7]; id=abc", "Cookie: [HIDDEN_1]"),  # a name is only a part of it
        ("Use Bearer [HIDDEN_7].", "Use Bearer [HIDDEN_7]."),  # the end of a sentence
        ("Bearer [HIDDEN_7]/x", "Bearer [HIDDEN_1]"),
        ("password=[HIDDEN_7]x9 token=abcdef", "password=[HIDDEN_7]x9 token=[HIDDEN_1]"),
    ],
)
def test_a_name_that_the_ai_repeats_stays_a_name(written, hidden):
    hider = Hider([Known("made-up-token-1", "CUSTOMER_A_TOKEN", is_credential=True)])
    assert hider.hide_ai(written).text == hidden
    assert json.loads(hider.hide_ai_json({"why": [written]}).text) == {"why": [hidden]}


def test_json_from_the_ai_is_hidden_by_value_and_by_field_name():
    hider = Hider([Known("made-up-token-1", "CUSTOMER_A_TOKEN", is_credential=True)])
    given = {
        "token": "[CUSTOMER_A_TOKEN]", "password": "Bearer [HIDDEN_3]", "api_key": "abc",
        "made-up-token-1": 1, "deep": [{"secret": {"a": 1}}, "x made-up-token-1"],
    }  # fmt: skip
    assert json.loads(hider.hide_ai_json(given).text) == {
        "token": "[CUSTOMER_A_TOKEN]", "password": "Bearer [HIDDEN_3]", "api_key": "[HIDDEN_1]",
        "[CUSTOMER_A_TOKEN]": 1, "deep": [{"secret": "[HIDDEN_2]"}, "x [CUSTOMER_A_TOKEN]"],
    }  # fmt: skip


def test_hidden_values_are_counted_by_kind():
    texts = ["[CUSTOMER_A_ID] [CUSTOMER_A_ID:form-2] [HIDDEN_1]", "[HIDDEN_2:left-out] [HIDDEN_1]"]
    more = ["[CUSTOMER_B_TOKEN] [literal:CUSTOMER_B_ID]"]
    assert hidden_by_kind([*texts, *more]) == {
        "customer IDs": 1, "credentials": 1, "other values": 2,
    }  # fmt: skip

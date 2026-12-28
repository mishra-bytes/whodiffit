"""Hiding secrets: docs/SECURITY.md section 4. All secrets here are made up."""

import base64
import itertools
import json
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor
from urllib.parse import quote

import pytest

from whodiffit.redact import (
    LEFT_OUT,
    LOOKS_LIKE_A_NAME,
    MOST_NAMES,
    Hidden,
    Hider,
    Known,
    SecretFound,
    UnsafeValue,
    check_saved,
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

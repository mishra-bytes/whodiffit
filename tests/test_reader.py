"""Searching the logs and documents, and checking each quote (INVESTIGATOR.md 4.2 and 5)."""

import random
import re
from dataclasses import replace

import pytest

from whodiffit.case import read_evidence
from whodiffit.db import Database, open_database
from whodiffit.reader import (
    MOST_CHARACTERS,
    MOST_LINES,
    MOST_QUOTES,
    Quote,
    WrongQuote,
    around,
    save_evidence,
    save_sources,
    search,
)
from whodiffit.redact import Hidden, Hider, Known, SecretFound

TOKEN = "made-up-token-for-1001"
KEY = "-----BEGIN PRIVATE KEY-----\nmadeup1\nmadeup2\n-----END PRIVATE KEY-----"


@pytest.fixture
def database():
    with open_database() as opened:
        opened.hider = Hider(
            [Known(TOKEN, "CUSTOMER_A_TOKEN", is_credential=True), Known("cust-1001")]
        )
        yield opened


def new_case(database: Database, **files: str) -> int:
    """A case with these files, such as `logs_app="..."` for logs/app.log."""
    case_id = database.insert("cases", state="running", started_at=0.0)
    save_sources(
        database,
        case_id,
        [(f"{name.replace('_', '/', 1)}.log", text) for name, text in files.items()],
    )
    return case_id


def new_cause(database: Database, case_id: int) -> int:
    change_set = database.insert("change_sets", case_id=case_id)
    return database.insert(
        "causes", case_id=case_id, change_set_id=change_set, suggested_by="agent"
    )


def cut_out(text: str, quote: Quote) -> str:
    """The place of a quote in a whole text, worked out in another way than the program does."""
    starts = [0, *(match.end() for match in re.finditer("\n", text))]
    start = starts[quote.start_line - 1] + quote.start_position
    return text[start : starts[quote.end_line - 1] + quote.end_position]


def whole_file(database: Database, quote: Quote) -> list[Quote]:
    """Every quote of a file, found by reading on before and after one of them."""
    found, waiting = {quote.row: quote}, [quote]
    while waiting:
        for each in around(database, waiting.pop()):
            if each.row not in found:
                found[each.row] = each
                waiting.append(each)
    return [found[row] for row in sorted(found)]


def every_result(database: Database, case_id: int, query: str, where: str) -> list[Quote]:
    seen = []
    while quotes := search(database, case_id, query, where, skip=len(seen))[0]:
        assert len(quotes) <= MOST_QUOTES
        seen += quotes
        assert len(seen) < 1000
    return seen


def test_a_quote_has_its_file_and_lines(database):
    lines = [f"line {number}" for number in range(1, 31)]
    lines[16] = "the permission orders.read is missing"
    case_id = new_case(database, logs_app="\n".join(lines), docs_api="nothing here")
    (quote,), total = search(database, case_id, "permission missing")
    assert total == 1 and quote.source_file.text == "logs/app.log"
    assert (quote.start_line, quote.end_line) == (11, 20)
    assert (quote.start_position, quote.end_position) == (0, len("line 20"))
    assert quote.text.text.split("\n") == lines[10:20]
    assert not quote.is_part


@pytest.mark.covers("CF-03")
def test_the_same_words_twice_in_a_long_line_are_two_places(database):
    words = "permission orders.read is missing"
    line = f"{'a ' * 600}{words} {'b ' * 600}{words} {'c ' * 600}"
    case_id = new_case(database, logs_app=f"first\n{line}\nlast")
    quotes, total = search(database, case_id, "permission missing")
    assert total == 2
    first, second = sorted(quotes, key=lambda quote: quote.start_position)
    for quote, place in ((first, line.index(words)), (second, line.rindex(words))):
        assert quote.is_part and quote.start_line == quote.end_line == 2
        assert quote.start_position <= place < place + len(words) <= quote.end_position
        assert line[quote.start_position : quote.end_position] == quote.text.text
    cause_id = new_cause(database, case_id)
    save_evidence(database, case_id, cause_id, second)
    (row,) = database.select("evidence")
    assert (row["start_position"], row["end_position"]) == (
        second.start_position,
        second.end_position,
    )
    # The words are right, but they do not stand at this place.
    for wrong in (
        replace(second, start_position=second.start_position - 1),
        replace(second, end_position=second.end_position + 1),
        replace(second, start_position=first.start_position, end_position=first.end_position),
    ):
        with pytest.raises(WrongQuote):
            save_evidence(database, case_id, cause_id, wrong)
    assert len(database.select("evidence")) == 1


@pytest.mark.covers("IN-22")
def test_a_quote_matches_the_saved_copy_after_the_file_has_changed(database, tmp_path):
    (tmp_path / "logs").mkdir()
    file = tmp_path / "logs/app.log"
    file.write_text("one\nthe permission is missing\nthree\n")
    case_id = database.insert("cases", state="running", started_at=0.0)
    save_sources(database, case_id, read_evidence(tmp_path))
    (before,), _ = search(database, case_id, "permission")
    file.write_text("everything is fine\n")
    (after,), _ = search(database, case_id, "permission")
    assert after == before
    save_evidence(database, case_id, new_cause(database, case_id), after)
    (row,) = database.select("evidence")
    assert row["quote"].text == "one\nthe permission is missing\nthree"
    assert (row["source_file"].text, row["start_line"], row["end_line"]) == ("logs/app.log", 1, 3)


@pytest.mark.parametrize(
    "wrong",
    [
        {"text": Hidden("the permission is there")},
        {"source_file": Hidden("logs/other.log")},
        {"start_line": 2},
        {"end_line": 2},
        {"end_line": 4},
        {"end_position": 99},
        {"start_line": 99, "end_line": 101},
    ],
    ids=str,
)
def test_a_quote_that_does_not_match_is_refused(database, wrong):
    case_id = new_case(database, logs_app="one\npermission\nthree", logs_other="one\ntwo")
    other_case = new_case(database, logs_app="one\ntwo\nthree")
    cause_id = new_cause(database, case_id)
    (quote,), _ = search(database, case_id, "permission")
    with pytest.raises(WrongQuote):
        save_evidence(database, case_id, cause_id, replace(quote, **wrong))
    with pytest.raises(WrongQuote):
        save_evidence(database, other_case, cause_id, quote)
    assert not database.select("evidence")


@pytest.mark.parametrize("seed", range(40))
def test_every_quote_matches_its_place_in_the_saved_copy(database, seed):
    chance = random.Random(seed)
    pieces = [
        "word ", "x" * 90, "y" * 900, " ", "\n", "\n", "\n\n", "é", "\r\n", "\u2028", "\0", "\t",
        "[", "]", "[HIDDEN_1]", TOKEN, f"token={'z' * 30}", KEY, "cust-1001", "नमस्ते", "a_b",
    ]  # fmt: skip
    raw = "needle " + "".join(chance.choices(pieces, k=chance.choice([5, 60, 400])))
    case_id = new_case(database, logs_before="other", logs_app=raw, logs_later="other")
    (quote, *_), _ = search(database, case_id, "needle")
    quotes = whole_file(database, quote)
    hidden = database.hider.hide_lines(raw).text
    names = re.findall(r"\[(?:literal:)*HIDDEN_\d+\]|\[CUSTOMER_A_TOKEN\]", hidden)
    cause_id = new_cause(database, case_id)
    position = 0
    for each in quotes:
        text = each.text.text
        assert text == cut_out(hidden, each)
        assert len(text) <= MOST_CHARACTERS and text.count("\n") < MOST_LINES
        assert each.end_line - each.start_line == text.count("\n")
        line = hidden.split("\n")[each.start_line - 1]
        assert each.is_part == (len(line) > MOST_CHARACTERS)
        assert hidden.startswith(text, position)  # nothing is left out, and nothing is there twice
        position += len(text) + (hidden[position + len(text) :].startswith("\n"))
        names = names[len(re.findall(r"\[(?:literal:)*[A-Z_\d]+\]", text)) :]
    assert position >= len(hidden.removesuffix("\n"))
    assert not names  # no name of a secret was cut in two
    with database.transaction():
        for each in quotes:
            save_evidence(database, case_id, cause_id, each)


def test_a_long_line_is_not_cut_inside_a_word_or_name(database):
    lengths = range(MOST_CHARACTERS - 45, MOST_CHARACTERS + 1)
    lines = {f"logs_{n}": f"{' ' * n}permission_missing {TOKEN} {'.' * 800}" for n in lengths}
    # A name can stand directly after a word.
    lines |= {f"docs_{n}": f"{'x' * n}={TOKEN} {'.' * 800}" for n in lengths}
    case_id = new_case(database, **lines)

    def files_with(text, where):
        found = every_result(database, case_id, text, where)
        return {quote.source_file.text for quote in found if text in quote.text.text}

    assert len(files_with("permission_missing", "logs")) == len(lengths)
    assert len(files_with("[CUSTOMER_A_TOKEN]", "logs")) == len(lengths)
    assert len(files_with("[CUSTOMER_A_TOKEN]", "docs")) == len(lengths)


@pytest.mark.parametrize("word", ["re\u0301sume\u0301", "नमस्ते", "प्रमाणीकरण"])
def test_a_long_line_is_not_cut_inside_a_word_with_marks(database, word):
    lengths = range(MOST_CHARACTERS - 15, MOST_CHARACTERS + 1)
    lines = {f"logs_{n}": f"{'.' * n} {word} {'.' * 900}" for n in lengths}
    assert len(every_result(database, new_case(database, **lines), word, "logs")) == len(lengths)


def test_the_lines_keep_their_numbers_after_a_secret_with_several_lines(database):
    case_id = new_case(database, logs_app=f"one\n{KEY}\nsix\nthe permission is missing")
    (quote,), _ = search(database, case_id, "permission")
    lines = quote.text.text.split("\n")
    assert lines.index("the permission is missing") + quote.start_line == 7
    assert "madeup" not in quote.text.text


def test_all_the_words_come_before_any_of_them(database):
    filler = "\n" * MOST_LINES
    text = filler.join(
        ["missing missing missing", "a permission", "nothing", "permission of the token is missing"]
    )
    quotes, total = search(database, new_case(database, logs_app=text), "missing permission")
    assert total == 3
    assert "permission of the token is missing" in quotes[0].text.text


def test_a_sign_without_a_word_changes_nothing(database):
    text = ("\n" * MOST_LINES).join(["missing missing", "permission is missing", "permission"])
    case_id = new_case(database, logs_app=text)
    plain = search(database, case_id, "missing permission")
    assert "permission is missing" in plain[0][0].text.text
    assert search(database, case_id, "missing \u26a0\ufe0f permission -") == plain


def test_a_rare_word_counts_more_than_a_common_one(database):
    words = ["the request", "the reply", "the token", "scope", "the end"]
    text = ("\n" * MOST_LINES).join(words)
    quotes, total = search(database, new_case(database, logs_app=text), "the missing scope")
    assert total == 5
    assert "scope" in quotes[0].text.text


def test_other_cases_do_not_change_the_order(database):
    text = ("\n" * MOST_LINES).join(["alpha one", "beta one", "filler", "filler"])
    case_id = new_case(database, logs_app=text)
    before = search(database, case_id, "alpha beta")
    for word in ("alpha", "beta"):
        new_case(database, logs_app=("\n" * MOST_LINES).join([word] * 50))
        assert search(database, case_id, "alpha beta") == before


@pytest.mark.parametrize(
    "query",
    ['"', "missing OR", "NOT missing", "missing*", "text:missing", "(missing", "NEAR(missing, 2)",
     "missing AND NOT permission", "^missing", "missing - permission", "mis\0 missing", "-missing",
     "missing'; DROP TABLE cases; --", '"missing" "', " ".join(f"w{n}" for n in range(400)) +
     " missing"],
)  # fmt: skip
def test_a_query_is_only_words(database, query):
    case_id = new_case(database, logs_app="the permission is missing")
    _, total = search(database, case_id, query)
    assert total == ("missing" in query)


@pytest.mark.parametrize("query", ["", " ", "-", "***", "\0", "nowhere"])
def test_nothing_found_is_a_normal_result(database, query):
    assert search(database, new_case(database, logs_app="missing"), query) == ([], 0)


def test_a_word_with_accents_or_marks_is_found(database):
    case_id = new_case(database, logs_app="cafe\u0301s नमस्ते STRASSE große grüße")
    for query in ("cafe\u0301s", "caf\u00e9s", "cafes", "नमस्ते", "strasse", "GRÜẞE", "große"):
        assert search(database, case_id, query)[1] == 1, query


@pytest.mark.parametrize(
    "text",
    ['"msg": "failed\\npermission missing"', '"msg": "a\\tpermission"', "?q=no%20permission%3Aread",
     "?q=%2Fpermission", "?q=%2fPERMISSION", "\\r\\npermission", "\\npermiss\u00edon",
     "failed\\npermission_missing", "?q=a%2Cpermission_missing"],
)  # fmt: skip
def test_a_word_after_an_escaped_sign_is_found(database, text):
    case_id = new_case(database, logs_app=f"{text}\n{'x' * 800}\nnothing")
    quotes, total = search(database, case_id, "permission")
    assert total == 1 and quotes[0].text.text == text  # the saved text is not changed for this


def test_a_word_that_only_ends_like_another_one_is_not_found(database):
    case_id = new_case(database, logs_app="none of the 20ones and no trate, 3able \\nones")
    for query in ("one", "rate", "ones", "able"):
        assert search(database, case_id, query)[1] == (query == "ones"), query


def test_damaged_json_with_a_secret_is_not_saved(database):
    text = 'started\n{"password": "made-up"x, "id": "made-up-2"}\npermission missing'
    case_id = new_case(database, logs_app=text)
    (quote,), _ = search(database, case_id, "permission")
    assert quote.text.text.split("\n") == [
        "started", '{"password"[HIDDEN_2:left-out]', "permission missing"
    ]  # fmt: skip
    assert database.left_out(case_id) == ["logs/app.log"]


def test_only_this_case_and_the_chosen_folder_are_searched(database):
    new_case(database, logs_app="missing in another case")
    case_id = new_case(database, logs_app="missing in a log", docs_logs="missing in a document")

    def texts(where):
        return {quote.text.text for quote in search(database, case_id, "missing", where)[0]}

    assert texts("logs") == {"missing in a log"}
    assert texts("docs") == {"missing in a document"}
    assert texts("both") == {"missing in a log", "missing in a document"}
    assert search(database, case_id, "missing")[1] == 2


def test_every_result_can_be_reached(database):
    text = "\n".join(f"missing {number}" for number in range(20 * MOST_LINES + 1))
    case_id = new_case(database, logs_app=text)
    assert search(database, case_id, "missing", skip=16)[1] == 21
    seen = every_result(database, case_id, "missing", "logs")
    assert len(seen) == len({quote.row for quote in seen}) == 21


def test_around_shows_the_same_file_only_and_in_order(database):
    lines = "\n".join(f"line {number}" for number in range(1, 101))
    case_id = new_case(database, logs_a=lines, logs_b="needle", logs_c=lines)
    (quote,), _ = search(database, case_id, "needle")
    assert around(database, quote) == []
    quote = search(database, case_id, "55")[0][0]
    assert [each.start_line for each in around(database, quote)] == [11, 21, 31, 41, 61, 71, 81, 91]
    # The next case has a file with the same name.
    first, second = (new_case(database, docs_same=f"needle {text}") for text in "ab")
    for case_id in (first, second):
        assert around(database, search(database, case_id, "needle")[0][0]) == []


def test_no_secret_is_in_the_saved_copy(database):
    raw = f"customer cust-1001 sent {TOKEN}\npassword=made-up-password\n{KEY}\n"
    new_case(database, logs_app=raw, docs_cust="cust-1001")
    database.insert("cases", state="running", started_at=0.0)
    save_sources(database, 2, [("logs/cust-1001.log", "text")])
    saved = "\n".join(database._connection.iterdump())
    for secret in (TOKEN, "cust-1001", "made-up-password", "madeup1"):
        assert secret not in saved


def test_the_complete_text_is_checked_before_it_is_divided(database, monkeypatch):
    """Otherwise a missed secret could be half in one passage and half in the next."""
    monkeypatch.setattr(Hider, "hide_lines", lambda self, raw: Hidden(raw))
    line = "." * (MOST_CHARACTERS - 5) + TOKEN + "." * MOST_CHARACTERS
    with pytest.raises(SecretFound):
        new_case(database, logs_app=line)
    assert not database.select("source_text")

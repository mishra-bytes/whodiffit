"""Searches the logs and documents of a case, and checks each quote.

See docs/INVESTIGATOR.md sections 4.2 and 5.

Only the saved copy is used. Its secrets are hidden, and it does not change during a case. It has
the lines of the user's files, with the same numbers. Each saved row is one passage: up to ten
lines, or a part of a line that is too long. A quote is always one whole passage.
"""

import math
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import islice, takewhile
from typing import Any, Literal

from whodiffit.db import Database
from whodiffit.redact import LOOKS_LIKE_A_NAME, Hidden

MOST_LINES = 10
MOST_CHARACTERS = 800
MOST_QUOTES = 8  # in one result


class WrongQuote(Exception):
    """A quote does not match the saved copy, so it is not evidence."""


@dataclass(frozen=True)
class Quote:
    row: int
    source_file: Hidden
    start_line: int
    end_line: int
    # In characters of the saved copy: from the start of `start_line`, and of `end_line`.
    start_position: int
    end_position: int
    text: Hidden
    is_part: bool  # of a line that is too long for one quote


def save_sources(
    database: Database, case_id: int, files: Iterable[tuple[str | Hidden, str | Hidden]]
) -> None:
    """Save a searchable copy of the files that the user allowed."""
    hider = database.hider
    with database.transaction():
        for name, raw in files:
            # Checked before it is divided. Later, a secret could be half in one passage.
            text = hider.second_check(hider.hide_lines(raw))
            for start_line, passage in passages(text):
                database.insert(
                    "source_text",
                    case_id=case_id,
                    source_file=hider.hide(name),
                    start_line=start_line,
                    text=Hidden(passage),
                )


def passages(text: str) -> Iterator[tuple[int, str]]:
    """Every line of the text once, in order, with the number of the first line of each passage."""
    first, kept = 1, []
    for number, line in enumerate(text.removesuffix("\n").split("\n"), start=1):
        if kept and (len(kept) == MOST_LINES or len("\n".join([*kept, line])) > MOST_CHARACTERS):
            yield first, "\n".join(kept)
            kept = []
        if len(line) > MOST_CHARACTERS:
            yield from ((number, part) for part in parts_of(line))
            continue
        if not kept:
            first = number
        kept.append(line)
    if kept:
        yield first, "\n".join(kept)


def parts_of(line: str) -> Iterator[str]:
    start = 0
    while len(line) - start > MOST_CHARACTERS:
        end = end_of_part(line, start)
        yield line[start:end]
        start = end
    yield line[start:]


def end_of_part(line: str, start: int) -> int:
    """Not in the middle of a word or of one of our names, unless it fills the whole part."""
    longest = end = start + MOST_CHARACTERS
    while end > start and all(is_in_a_word(each) for each in line[end - 1 : end + 1]):
        end -= 1
    bracket = line.rfind("[", start, end)
    name = LOOKS_LIKE_A_NAME.match(line, bracket) if bracket != -1 else None
    if name and name.end() > end:
        end = bracket
    return end if end > start else longest


def search(
    database: Database,
    case_id: int,
    query: str,
    where: Literal["logs", "docs", "both"] = "both",
    skip: int = 0,
) -> tuple[list[Quote], int]:
    """The next quotes, the best first, and how many there are in all.

    Passages with all the words come first, then those with any of them. More words and rarer words
    count more. If two passages are the same in this, the earlier one comes first.
    """
    folder = "" if where == "both" else f"{where}/"
    found = [database.rows_with(case_id, folder, word) for word in words_in(query)]
    total = len(set().union(*found))
    # Worked out from this case only, so that other saved cases never change the order. A word that
    # some passages lack always adds something, so one with all the words has the highest score.
    scores: dict[int, float] = {}
    for rows in found:
        for row in rows:
            scores[row] = scores.get(row, 0.0) + math.log(total / len(rows))
    ordered = sorted(scores, key=lambda row: (-scores[row], row))
    chosen = ordered[skip : skip + MOST_QUOTES]
    return [quote_of(database, database.text_row(row)) for row in chosen], total


def is_in_a_word(character: str) -> bool:
    """A letter, a digit, `_`, or a mark on a letter, such as an accent."""
    return (
        character.isalnum() or character == "_" or unicodedata.category(character).startswith("M")
    )


def words_in(query: str) -> list[str]:
    """Without any sign, so that nothing in a query is search syntax."""
    only_words = "".join(each if is_in_a_word(each) else " " for each in query.lower())
    return list(dict.fromkeys(only_words.split()))


def around(database: Database, quote: Quote) -> list[Quote]:
    """What stands before and after a quote in its file, in the order of the file."""
    row = database.text_row(quote.row)
    before, after = (
        list(islice(database.text_beside(row, step), MOST_QUOTES // 2)) for step in (-1, 1)
    )
    return [quote_of(database, each) for each in [*reversed(before), *after]]


def quote_of(database: Database, row: dict[str, Any]) -> Quote:
    def is_same_line(other: dict[str, Any]) -> bool:
        return other["start_line"] == row["start_line"]  # only parts of one line share a number

    earlier = list(takewhile(is_same_line, database.text_beside(row, -1)))
    later = any(takewhile(is_same_line, database.text_beside(row, 1)))
    lines = row["text"].text.split("\n")
    start = sum(len(part["text"].text) for part in earlier)
    return Quote(
        row=row["row"],
        source_file=row["source_file"],
        start_line=row["start_line"],
        end_line=row["start_line"] + len(lines) - 1,
        start_position=start,
        end_position=start + len(lines[-1]),  # only a part of a line starts after its beginning
        text=row["text"],
        is_part=bool(earlier) or later,
    )


def save_evidence(database: Database, case_id: int, cause_id: int, quote: Quote) -> int:
    """Read the place again in the saved copy, and save the quote only if it says the same."""
    if text_at(database, case_id, quote) != quote.text.text:
        raise WrongQuote("This quote does not match the saved copy of the file.")
    return database.insert(
        "evidence",
        cause_id=cause_id,
        source_file=quote.source_file,
        start_line=quote.start_line,
        end_line=quote.end_line,
        start_position=quote.start_position,
        end_position=quote.end_position,
        quote=quote.text,
    )


def text_at(database: Database, case_id: int, place: Quote) -> str | None:
    """What the saved copy has at the positions of a quote. None if there is no such place."""
    rows = database.select(
        "source_text",
        case_id=case_id,
        source_file=place.source_file,
        start_line=place.start_line,
    )
    lines = "".join(row["text"].text for row in rows).split("\n")
    lines = lines[: place.end_line - place.start_line + 1]
    if not rows or place.start_line + len(lines) - 1 != place.end_line:
        return None
    if place.end_position > len(lines[-1]):
        return None
    lines[-1] = lines[-1][: place.end_position]
    lines[0] = lines[0][place.start_position :]
    return "\n".join(lines)

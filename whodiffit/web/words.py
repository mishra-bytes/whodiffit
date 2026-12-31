"""How the web page names settings, values and changes (docs/DESIGN.md).

Every sentence here is made by code from saved rows. The AI never writes one of them.
"""

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from whodiffit.case import Role
from whodiffit.compare import names_in

LONGEST = 300  # characters of one value. The full report has more of it.
LONGEST_IN_TEXT = 40
MOST_NAMED = 3

# A kind, such as `code`, and a text. The templates and the script draw every kind in the same way.
type Piece = tuple[str, str]


@dataclass(frozen=True)
class Setting:
    """One difference, as the page shows it. A value is None if that setup does not have it."""

    name: str  # such as `headers.x-version`
    short: str  # such as `x-version`, if no other difference has this name
    working: str | None
    failing: str | None
    is_item: bool  # its name says it all, such as a permission

    def value(self, role: Role) -> str | None:
        return self.working if role == "working" else self.failing


def settings_of(differences: Sequence[tuple[str, str | None, str | None]]) -> list[Setting]:
    """From the path and the two saved JSON values of each difference."""
    full = [".".join(names_of(path)) for path, _, _ in differences]
    short = [".".join(names_of(path)[1:]) for path, _, _ in differences]
    is_used_again = {name for names in (full, short) for name, n in Counter(names).items() if n > 1}
    found = []
    for (path, *saved), name, last in zip(differences, full, short, strict=True):
        if name in is_used_again:  # such as the setting `a.b`, and `b` inside the setting `a`
            name = path
        if not last or last in is_used_again:
            last = name
        values = [None if each is None else json.loads(each) for each in saved]
        is_item = None in saved and names_in(path)[-1:] in [(value,) for value in values]
        if is_item:
            word = "granted" if path.startswith("/permissions/") else "in the list"
            shown = [None if each is None else word for each in saved]
        else:
            shown = shown_values(values, saved)
        found.append(Setting(name, last, *shown, is_item=is_item))
    return found


def names_of(path: str) -> tuple[str, ...]:
    names = names_in(path)
    return names[1:] if names[0] == "request" and len(names) > 1 else names


def shown_values(values: list, saved: list[str | None]) -> list[str | None]:
    """Text without its quotation marks, if nobody can mistake it for something else."""
    there = [value for value, each in zip(values, saved, strict=True) if each is not None]
    texts = [v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for v in there]
    is_odd = any(isinstance(v, str) and (v != v.strip() or v in ("", "null")) for v in there)
    if is_odd or len(set(texts)) < len(texts):  # `1` and `"1"` are two values
        texts = [json.dumps(v, ensure_ascii=False) for v in there]
    short = iter(text if len(text) <= LONGEST else f"{text[:LONGEST]}…" for text in texts)
    return [None if each is None else next(short) for each in saved]


# --- Changes


def in_text(setting: Setting, role: Role) -> str:
    value = setting.value(role) or ""
    return value if len(value) <= LONGEST_IN_TEXT else f"the value of the {role} setup"


def action(setting: Setting, to: Role) -> str:
    """What it takes to give a setup the value of the setup `to`."""
    if setting.value(to) is None:
        return "remove"
    return "add" if None in (setting.working, setting.failing) else "change"


def change_of(settings: Sequence[Setting], to: Role) -> list[Piece]:
    """Such as `x-version` to 2, or Add `orders.read`."""
    if len(settings) > MOST_NAMED:
        return [("text", f"{len(settings)} settings together")]
    pieces: list[Piece] = []
    for setting in settings:
        if pieces:
            pieces.append(("text", ", "))
        what = action(setting, to)
        if what != "change":
            pieces.append(("text", f"{what.capitalize()} " if not pieces else f"{what} "))
        pieces.append(("code", setting.short))
        if what == "change":
            pieces.append(("text", f" to {in_text(setting, to)}"))
        elif what == "add" and not setting.is_item:
            pieces.append(("text", f" with the value {in_text(setting, to)}"))
    return pieces


def copied_change(settings: Sequence[Setting], to: Role) -> str:
    """Such as `set to 2`, for the copied report."""
    if len(settings) == 1 and action(settings[0], to) != "change":
        text = plain(change_of(settings, to))
        return text[0].lower() + text[1:]
    values = [setting.value(to) for setting in settings]
    return "set to " + " and ".join("missing" if each is None else each for each in values)


def plain(pieces: Sequence[Piece]) -> str:
    return "".join(text for _, text in pieces)


def named(settings: Sequence[Setting]) -> list[Piece]:
    """The settings of one cause, such as `x-version` with `region`."""
    if len(settings) == 1:
        return [("code", settings[0].name)]
    shown = settings if len(settings) <= MOST_NAMED else settings[: MOST_NAMED - 1]
    pieces: list[Piece] = []
    for setting in shown:
        pieces += [("text", " with ")] * bool(pieces) + [("code", setting.short)]
    if len(shown) < len(settings):
        pieces.append(("text", f" and {len(settings) - len(shown)} more"))
    return pieces


def together(settings: Sequence[Setting]) -> str:
    """The same as a part of a sentence, such as `x-version and region together`."""
    if len(settings) == 1:
        return settings[0].short
    if len(settings) > MOST_NAMED:
        return f"{len(settings)} settings together"
    names = [setting.short for setting in settings]
    return f"{', '.join(names[:-1])} and {names[-1]} together"


def doing(settings: Sequence[Setting], to: Role) -> str:
    """Such as `Changing x-version to 2`."""
    if len(settings) > 1:
        return f"Changing {together(settings)}"
    (setting,) = settings
    what = action(setting, to)
    if what == "remove":
        return f"Removing {setting.short}"
    if what == "change":
        return f"Changing {setting.short} to {in_text(setting, to)}"
    value = "" if setting.is_item else f" with the value {in_text(setting, to)}"
    return f"Adding {setting.short}{value}"


def opposite(settings: Sequence[Setting]) -> str:
    """The change in the working setup, after `doing` named the one in the failing setup."""
    if len(settings) > 1:
        return "The opposite change"
    what = action(settings[0], "failing")
    if what == "change":
        return f"Changing it to {in_text(settings[0], 'failing')}"
    return "Removing it" if what == "remove" else "Adding it"


# --- What the tests showed about a cause


def both_ways(settings: Sequence[Setting]) -> str:
    return (
        f"{doing(settings, 'working')} fixes the failing setup. "
        f"{opposite(settings)} breaks the working setup."
    )


def one_way(settings: Sequence[Setting], kind: str) -> str:
    if kind == "repair":
        return (
            f"{doing(settings, 'working')} fixes the failing setup, but the opposite change does "
            "not break the working setup."
        )
    return (
        f"{doing(settings, 'failing')} breaks the working setup, but the opposite change does not "
        "fix the failing setup."
    )

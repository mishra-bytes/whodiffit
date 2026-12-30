"""Finds the differences between the two setups (docs/TEST_ENGINE.md section 2)."""

import json
from dataclasses import dataclass
from enum import Enum
from graphlib import CycleError, TopologicalSorter
from typing import Final, Literal

from pydantic import JsonValue

from whodiffit.case import ROLES, Case, CaseError, RequestChange, Role
from whodiffit.redact import SHORTEST_CREDENTIAL, Hider, Known

type ChangeType = Literal["automatic", "manual", "not testable"]


class Missing(Enum):
    """A value that is not there. It is not the same as an explicit null."""

    MISSING = "missing"


MISSING: Final = Missing.MISSING
type Found = JsonValue | Missing


def same(first: Found, second: Found) -> bool:
    """Types count: `1`, `1.0`, `"1"` and `true` are four values. Python's `==` mixes some up."""
    if first is MISSING or second is MISSING:
        return first is second
    return json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def pointer(names: tuple[str, ...]) -> str:
    """A JSON Pointer, such as `/request/headers/x-api-version`."""
    return "".join("/" + name.replace("~", "~0").replace("/", "~1") for name in names)


def names_in(path: str) -> tuple[str, ...]:
    return tuple(name.replace("~1", "/").replace("~0", "~") for name in path.split("/")[1:])


def fields_of(path: str, unordered: list[str]) -> tuple[str, ...]:
    """The names of the fields that the value of a difference is in.

    The last name of an item of an unordered list is the item itself, and no field.
    """
    parent = path.rpartition("/")[0]
    return names_in(parent if parent in unordered else path)


def find(document: Found, path: str) -> Found:
    """The value at a JSON Pointer."""
    for name in names_in(path):
        if isinstance(document, dict):
            document = document.get(name, MISSING)
        elif isinstance(document, list) and name.isdecimal() and int(name) < len(document):
            document = document[int(name)]
        else:
            return MISSING
    return document


@dataclass(frozen=True)
class Difference:
    path: str
    working: Found
    failing: Found
    changes_every_run: bool = False
    # What it takes to change this difference in each setup.
    type_in_working: ChangeType = "not testable"
    type_in_failing: ChangeType = "not testable"


@dataclass(frozen=True)
class Unit:
    """The smallest thing that can be changed: one difference, or one confirmed group."""

    differences: tuple[Difference, ...]  # a confirmed group is changed in this order

    def type_in(self, role: Role) -> ChangeType:
        types = {getattr(difference, f"type_in_{role}") for difference in self.differences}
        if "not testable" in types:
            return "not testable"
        return "manual" if "manual" in types else "automatic"


def differences_between(
    working: Found, failing: Found, unordered: frozenset[str] = frozenset(), at: tuple = ()
) -> list[tuple[str, Found, Found]]:
    """Every path where two JSON values differ, with both values."""
    if same(working, failing):
        return []
    if isinstance(working, dict) and isinstance(failing, dict):
        names = sorted(working.keys() | failing.keys())
        pairs = [(name, working.get(name, MISSING), failing.get(name, MISSING)) for name in names]
    elif isinstance(working, list) and isinstance(failing, list):
        if pointer(at) in unordered:
            return differences_in_items(working, failing, at)
        if len(working) != len(failing):
            return [(pointer(at), working, failing)]
        pairs = [
            (str(place), first, second)
            for place, (first, second) in enumerate(zip(working, failing, strict=True))
        ]
    else:
        return [(pointer(at), working, failing)]
    found = []
    for name, first, second in pairs:
        found += differences_between(first, second, unordered, (*at, name))
    return found


def differences_in_items(
    working: list, failing: list, at: tuple[str, ...]
) -> list[tuple[str, Found, Found]]:
    """One difference for each item that is not in both lists equally often."""

    def value(items: list, item: JsonValue) -> Found:
        copies = [other for other in items if same(other, item)]
        return MISSING if not copies else copies[0] if len(copies) == 1 else copies

    names = {item_name(item): item for item in working + failing}
    pairs = [(name, value(working, item), value(failing, item)) for name, item in names.items()]
    return [
        (pointer((*at, name)), first, second)
        for name, first, second in sorted(pairs, key=lambda pair: pair[0])
        if not same(first, second)
    ]


def item_name(item: JsonValue) -> str:
    """How a path names an item of an unordered list. `1` and `"1"` need two names."""
    if isinstance(item, str) and not item.startswith("json:"):
        return item
    return f"json:{json.dumps(item, sort_keys=True)}"


def items_to_hide(case: Case, hider: Hider) -> list[Known]:
    """Items that stand in the path of a difference, and hold what only a field name gives away.

    In a value, such as `{"customer": "42"}`, `hider` finds it by its field. In a path it cannot.
    """
    found = []
    for path in case.rules.unordered:
        for role in ROLES:
            items = find(case.setups[role].compared(), path)
            for item in items if isinstance(items, list) else []:
                name = item_name(item)
                hidden = json.loads(hider.hide_json(item, names_in(path)).text)
                if item_name(hidden) != hider.hide(name).text:
                    whole = pointer((*names_in(path), name))
                    own = whole.rpartition("/")[2]
                    found.append(Known(own if len(own) >= SHORTEST_CREDENTIAL else whole))
    return found


def compare_setups(case: Case) -> list[Difference]:
    """Every difference that could be a cause, sorted by path."""
    documents = [case.setups[role].compared() for role in ROLES]
    found = differences_between(*documents, frozenset(case.rules.unordered))
    own_values = [
        value
        for target in case.rules.targets.values()
        for value in [target.customer, *target.resources.values()]
        if value
    ]
    types = {}
    for change in case.rules.changes:
        if isinstance(change, RequestChange):
            types[change.path, "working"] = types[change.path, "failing"] = "automatic"
        else:
            is_automatic = change.kind == "server" and not change.new_credential
            types[change.path, change.setup] = "automatic" if is_automatic else "manual"
    requests = {change.path for change in case.rules.changes if change.kind == "request"}
    differences = []
    for path, working, failing in sorted(found, key=lambda each: each[0]):
        if path in requests and any(contains(v, own_values) for v in (working, failing)):
            raise CaseError(
                "A change in the request would copy the ID or resource of one customer into the "
                "request of the other. Write {customer} or {resource:name} there instead."
            )
        differences.append(
            Difference(
                path,
                working,
                failing,
                changes_every_run=any(
                    path == named or path.startswith(f"{named}/")
                    for named in case.rules.changes_every_run
                ),
                type_in_working=types.get((path, "working"), "not testable"),
                type_in_failing=types.get((path, "failing"), "not testable"),
            )
        )
    check_paths(case, {difference.path for difference in differences}, documents)
    return differences


def contains(value: Found, own_values: list[str]) -> bool:
    """Whether a customer's own ID or resource is in this value."""
    if isinstance(value, dict):
        return any(contains(part, own_values) for part in [*value, *value.values()])
    if isinstance(value, list):
        return any(contains(part, own_values) for part in value)
    if value is MISSING or value is None or isinstance(value, bool):
        return False
    # A short ID, such as 42, is often part of something else. So only the whole value counts.
    return any(own == str(value) or len(own) >= 6 and own in str(value) for own in own_values)


def check_paths(case: Case, different: set[str], documents: list[dict]) -> None:
    """A path that is in neither setup is probably a typing mistake, so it is refused."""

    def is_there(document: dict, path: str) -> bool:
        *parents, name = names_in(path)
        if pointer(tuple(parents)) in case.rules.unordered:
            items = find(document, pointer(tuple(parents)))
            return isinstance(items, list) and name in map(item_name, items)
        return find(document, path) is not MISSING

    named = [change.path for change in case.rules.changes]
    named += [*case.rules.unordered, *case.rules.changes_every_run, *sum(case.rules.groups, [])]
    for number, path in enumerate(named, start=1):
        if path not in different and not any(is_there(each, path) for each in documents):
            raise CaseError(
                f"case.toml names a path that is in neither setup. It is path number {number}, "
                "counting those in `changes`, `unordered`, `changes_every_run` and `groups`."
            )


def make_units(differences: list[Difference], groups: list[list[str]]) -> list[Unit]:
    """Confirmed groups that share a setting become one. The order in the file does not matter."""
    by_path = {difference.path: difference for difference in differences}
    follows: dict[str, set[str]] = {}  # path to the paths that must be changed before it
    group_of: dict[str, set[str]] = {}
    for group in groups:
        merged = set(group).union(*(group_of.get(path, set()) for path in group))
        for path in merged:
            group_of[path] = merged
        for earlier, later in zip([None, *group], group, strict=False):
            follows.setdefault(later, set()).update({earlier} - {None})
    units, done = [], set()
    for path in sorted(by_path):
        if path not in done:
            members = in_order(
                {member: follows.get(member, set()) for member in group_of.get(path, {path})}
            )
            done.update(members)
            # A setting that is the same in both setups links groups, but it needs no change.
            units.append(Unit(tuple(by_path[each] for each in members if each in by_path)))
    return units


def in_order(follows: dict[str, set[str]]) -> list[str]:
    sorter, ordered = TopologicalSorter(follows), []
    try:
        sorter.prepare()
    except CycleError:
        raise CaseError(
            "Two groups in case.toml share settings but list them in opposite orders."
        ) from None
    while sorter.is_active():
        ready = sorted(sorter.get_ready())
        ordered += ready
        sorter.done(*ready)
    return ordered

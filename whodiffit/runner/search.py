"""Searches for a cause without AI (docs/TEST_ENGINE.md section 7).

It only chooses what to test next. The runner runs each test, and only `proof.py` sets a label.
"""

import re
from dataclasses import dataclass
from itertools import combinations

from whodiffit.case import ROLES, Case, read_evidence
from whodiffit.compare import Unit, names_in
from whodiffit.db import Database
from whodiffit.runner.checks import Result
from whodiffit.runner.proof import HOPED, SETUP_OF, UNCHANGED, Kind, shown_by
from whodiffit.runner.runner import DECLINED, CaseStopped, Runner, paths_of

MOST_MANUAL_SETS = 6
UNITS_IN_THREES = 6  # sets of three come only from the first units

type Paths = frozenset[str]


@dataclass(frozen=True)
class NotExplored:
    """What the report must list. Each set is given by the paths of its differences."""

    not_testable: list[Paths]  # units that cannot be changed in at least one of the setups
    declined: list[Paths]
    manual_sets: list[Paths]  # not tested: over the most sets, or not reached or not finished
    single_units: list[Paths]
    pairs: list[Paths]  # without those in `manual_sets`


@dataclass(frozen=True)
class Found:
    """Where a search ended. `cause_id` is the smallest Verified cause, if there is one."""

    cause_id: int | None
    # True if every smaller set was rejected. False means "Verified, may not be minimal".
    is_minimal: bool = False
    stopped: str | None = None  # why the case stopped, if it did


def in_priority(case: Case, units: list[Unit]) -> list[Unit]:
    """Units named in the failing reply or the logs come first, then the rest by path."""
    reply = case.setups["failing"].response.model_dump_json()
    texts = [reply, *(text for name, text in read_evidence(case.folder) if name.startswith("logs"))]

    def is_named(unit: Unit) -> bool:
        # The place in a list is only a number, so it names nothing.
        names = {
            next((name for name in reversed(names_in(each.path)) if not name.isdecimal()), "")
            for each in unit.differences
        } - {""}
        return any(
            re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.IGNORECASE)
            for name in names
            for text in texts
        )

    return sorted(units, key=lambda unit: not is_named(unit))  # keeps the order by path


class Search:
    """One search in one case. `order` has every unit, the most likely first."""

    def __init__(self, runner: Runner, database: Database, order: list[Unit]):
        self._runner = runner
        self._database = database
        self._order = order
        # What one step can change without the user, and in both directions.
        self._automatic = [unit for unit in order if types_of(unit) == {"automatic"}]
        self._manual = [unit for unit in order if "manual" in types_of(unit)]

    def run(self, suspected: int | None = None) -> Found:
        """Section 7.2, from a suspected cause if there is one. Then section 7.3."""
        try:
            units = self._search(suspected)
        except CaseStopped as problem:
            return Found(None, stopped=str(problem))
        return Found(None) if units is None else self.make_smaller(units)

    def make_smaller(self, units: list[Unit]) -> Found:
        """Section 7.3: leave out one unit at a time of a Verified set."""
        cause_id = self._runner.add_cause(units, "search")
        try:
            while len(units) > 1:
                is_minimal = True
                for unit in sorted(units, key=lambda each: each.differences[0].path):
                    rest = [each for each in units if each is not unit]
                    if self._is_verified(rest):
                        units, cause_id = rest, self._runner.add_cause(rest, "search")
                        break
                    shown = self._shown(rest)
                    is_minimal &= any(shown[kind] == UNCHANGED[SETUP_OF[kind]] for kind in HOPED)
                else:
                    return Found(cause_id, is_minimal)
        except CaseStopped as problem:  # what is Verified stays so
            return Found(cause_id, stopped=str(problem))
        return Found(cause_id, is_minimal=True)

    def not_explored(self) -> NotExplored:
        tests = self._runner.tests_by_set()
        reached = {
            paths
            for paths, rows in tests.items()
            if any(row["state"] == "finished" for row in rows)
        }
        declined = [
            paths
            for paths, rows in tests.items()
            if any(row["invalid_reason"] == DECLINED for row in rows)
        ]

        def not_reached(sets: list[list[Unit]]) -> list[Paths]:
            found = [frozenset(paths_of(units)) for units in sets]
            return [paths for paths in found if paths not in reached and paths not in declined]

        testable = [unit for unit in self._order if "not testable" not in types_of(unit)]
        manual_sets = not_reached(self._manual_sets())
        pairs = not_reached([list(pair) for pair in combinations(testable, 2)])
        return NotExplored(
            [frozenset(paths_of([u])) for u in self._order if "not testable" in types_of(u)],
            declined,
            manual_sets,
            not_reached([[unit] for unit in self._automatic]),
            [pair for pair in pairs if pair not in manual_sets],
        )

    # --- The steps of section 7.2

    def _search(self, suspected: int | None) -> list[Unit] | None:
        if suspected is not None and (found := self._grow(self._runner.causes()[suspected])):
            return found
        for kind in ("break", "repair"):
            units = self._ddmin(kind, self._changed_by_program(kind))
            if units and (found := self._grow(units)):
                return found
        return self._try_manual_sets() or self._try_small_sets()

    def _grow(self, units: list[Unit]) -> list[Unit] | None:
        """Test a set. If only one direction worked, look for what the other one still needs."""
        if self._is_verified(units):
            return units
        shown = self._shown(units)
        for kind, other in (("repair", "break"), ("break", "repair")):
            can_change = all(unit.type_in(SETUP_OF[kind]) != "not testable" for unit in units)
            if shown[other] == HOPED[other] and can_change:
                rest = [
                    unit
                    for unit in self._changed_by_program(kind)
                    if unit not in units and "not testable" not in types_of(unit)
                ]
                more = self._ddmin(kind, rest, units)
                if more and self._is_verified([*units, *more]):
                    return [*units, *more]
        return None

    def _try_manual_sets(self) -> list[Unit] | None:
        for units in self._manual_sets():
            if self._manual_sets_tested() >= MOST_MANUAL_SETS:
                return None
            if self._is_verified(units):
                return units
        return None

    def _manual_sets_tested(self) -> int:
        """In the whole case, so also those from an earlier step or an earlier search."""
        manual = paths_of(self._manual)
        return sum(
            bool(paths & manual) and any(row["kind"] != "search" for row in rows)
            for paths, rows in self._runner.tests_by_set().items()
        )

    def _manual_sets(self) -> list[list[Unit]]:
        """Each manual unit alone, and with each automatic set that worked in one direction."""
        one_way = [
            units
            for units in self._runner.causes().values()
            if all(unit in self._automatic for unit in units)
            and [kind for kind, result in self._shown(units).items() if result == HOPED[kind]]
            in (["repair"], ["break"])
        ]
        return [[*units, manual] for manual in self._manual for units in ([], *one_way)]

    def _try_small_sets(self) -> list[Unit] | None:
        """Settings can hide each other, so that changing all of them shows nothing."""
        units = self._automatic
        places = range(len(units))
        pairs = sorted(combinations(places, 2), key=sum)
        threes = combinations(range(min(UNITS_IN_THREES, len(units))), 3)
        for chosen in [*((place,) for place in places), *pairs, *threes]:
            tried = [units[place] for place in chosen]
            if (
                not self._has_label(tried)
                and self._is_hit("break", tried)
                and self._is_hit("repair", tried)
                and self._is_verified(tried)
            ):
                return tried
        return None

    # --- ddmin

    def _ddmin(
        self, kind: Kind, units: list[Unit], always: list[Unit] | None = None
    ) -> list[Unit] | None:
        """A small part of `units` that still gives the hoped result, together with `always`."""

        def is_hit(part: list[Unit]) -> bool:
            return self._is_hit(kind, [*(always or []), *part])

        if not units or not is_hit(units):
            return None
        count = 2
        while len(units) > 1:
            size = len(units)
            parts = [units[n * size // count : (n + 1) * size // count] for n in range(count)]
            if smaller := next((part for part in parts if is_hit(part)), None):
                units, count = smaller, 2
                continue
            # With two parts, what is left without one of them is the other one.
            others = ([u for u in units if u not in part] for part in parts if count > 2)
            if smaller := next((rest for rest in others if is_hit(rest)), None):
                units, count = smaller, max(count - 1, 2)
                continue
            if count >= size:
                break
            count = min(size, 2 * count)
        return units

    # --- What is asked and what is saved

    def _changed_by_program(self, kind: Kind) -> list[Unit]:
        return [unit for unit in self._order if unit.type_in(SETUP_OF[kind]) == "automatic"]

    def _is_hit(self, kind: Kind, units: list[Unit]) -> bool:
        return self._runner.search_test(kind, units) == HOPED[kind]

    def _is_verified(self, units: list[Unit]) -> bool:
        return self._runner.prove(self._runner.add_cause(units, "search")) == "Verified"

    def _shown(self, units: list[Unit]) -> dict[Kind, Result | None]:
        return shown_by(self._database, self._runner.add_cause(units, "search"))

    def _has_label(self, units: list[Unit]) -> bool:
        return any(
            paths_of(known) == paths_of(units)
            and self._database.select("causes", id=cause_id)[0]["label"] is not None
            for cause_id, known in self._runner.causes().items()
        )


def types_of(unit: Unit) -> set[str]:
    return {unit.type_in(role) for role in ROLES}

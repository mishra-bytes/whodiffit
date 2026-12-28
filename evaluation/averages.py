"""Averages with their 95% ranges, and the differences between versions (docs/TESTING.md 7.3).

The case is what counts, not the run. Repeats of one case are averaged first, and a case that is
drawn again brings all its runs from all versions.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

DRAWS = 10_000
SEED = 20_260_707  # fixed and published, so that anybody can work the ranges out again

type Value = float | None  # None if the measure does not apply


@dataclass(frozen=True)
class Estimate:
    average: float
    low: float
    high: float


def mean(values: Sequence[Value]) -> Value:
    """Only of the values that apply. None if there are none."""
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def draw_cases(kinds: Mapping[str, str], draws: int = DRAWS, seed: int = SEED) -> list[list[str]]:
    """Cases drawn again at random, as many of each kind as there are. `kinds` is by case."""
    source = random.Random(seed)
    of_kind: dict[str, list[str]] = {}
    for case, kind in sorted(kinds.items()):
        of_kind.setdefault(kind, []).append(case)
    return [
        [case for cases in of_kind.values() for case in source.choices(cases, k=len(cases))]
        for _ in range(draws)
    ]


def estimate(
    by_case: Mapping[str, Value],
    drawn: Sequence[Sequence[str]],
    against: Mapping[str, Value] | None = None,
) -> Estimate | None:
    """The average over the cases, and the range of the middle 95% of the drawn averages.

    With `against`, it is the difference between two versions, on the same drawn cases.
    """
    versions = [by_case] if against is None else [by_case, against]
    averages = [mean([*version.values()]) for version in versions]
    if None in averages:
        return None

    def difference(numbers: Sequence[Value]) -> Value:
        if None in numbers:
            return None  # none of the drawn cases has this measure
        return numbers[0] - sum(numbers[1:])

    found = sorted(
        value
        for cases in drawn
        if (value := difference([mean([version[case] for case in cases]) for version in versions]))
        is not None
    )
    return Estimate(difference(averages), percentile(found, 0.025), percentile(found, 0.975))


def percentile(ordered: Sequence[float], share: float) -> float:
    return ordered[round(share * (len(ordered) - 1))]

"""The fixed repeat rules (docs/TEST_ENGINE.md section 4). `case.toml` cannot change them."""

from collections import Counter
from collections.abc import Sequence
from typing import Any

from whodiffit.runner.checks import Result

# Saved with each case, so that a label can be worked out again with the same rules.
RULES: dict[str, Any] = {
    "start": {"needed": 7, "most": 8},
    "search": {"lead": 2, "most": 9},
    "unchanged": {"lead": 3, "most": 9},
    "test": {"lead": 3, "most": 9},
    "rounds": 2,
}


def settled(readings: Sequence[Result], rule: dict[str, int]) -> Result | None:
    """What a condition settles on. None as long as it needs more readings."""
    is_last = len(readings) >= rule["most"]
    # Three kinds of readings, so there are always at least two numbers. Unclear is its own kind.
    kinds: list[Result] = ["pass", "target failure", "unclear"]
    counted = Counter({kind: 0 for kind in kinds} | Counter(readings)).most_common(2)
    (first, most), (_, second) = counted
    if "needed" in rule:
        if not is_last:
            return None
        return first if most >= rule["needed"] else "unclear"
    if most - second >= rule["lead"]:
        return first
    return "unclear" if is_last else None

"""The published result of all runs (docs/TESTING.md sections 5 and 7.3).

It is written also if whodiffit does not win. If runs are missing, there are no averages, because
the versions could then not be compared on the same cases.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from evaluation.averages import DRAWS, SEED, Estimate, Value, draw_cases, estimate, mean
from evaluation.one_run import VERSION_NAMES, Record, Version
from evaluation.practice_cases import KINDS
from evaluation.schedule import Plan

NOT_APPLICABLE = "not applicable"


@dataclass(frozen=True)
class Measure:
    name: str
    of: Callable[[Record], Value]
    is_share: bool = True


def scored(name: str) -> Callable[[Record], Value]:
    def value(record: Record) -> Value:
        found = record.score[name]
        return None if found is None else float(found)

    return value


MAIN = Measure("Correct diagnosis", scored("correct_diagnosis"))
MEASURES = (
    MAIN,
    Measure("Correct repair", scored("correct_repair")),
    Measure("Diagnosis right, with extras", scored("diagnosis_with_extras")),
    Measure("Repair right, with extras", scored("repair_with_extras")),
    Measure("Firm diagnosis", scored("is_firm")),
    Measure("Rightly no firm answer, of cases without proof", scored("correct_no_firm_answer")),
    Measure("A correct Verified finding, of provable cases", scored("has_correct_verified")),
    Measure("First idea right", scored("correct_first_idea")),
    Measure("The search was used", lambda record: as_number(record.used_the_search)),
    Measure("Ideas suggested", scored("ideas"), is_share=False),
    Measure("Requests", lambda record: record.requests, is_share=False),
    Measure("AI calls", lambda record: record.ai_calls, is_share=False),
    Measure("AI cost in dollars", lambda record: record.cost / 1_000_000, is_share=False),
    Measure("Seconds", lambda record: record.seconds, is_share=False),
)
COMPARISONS: tuple[tuple[Version, Version], ...] = ((3, 1), (3, 2))

LIMITS_OF_THE_SET = (
    "The set is designed to show fairly large differences between versions. Smaller ones may not "
    "be visible.",
    "How well it shows a difference of 25 points depends on how often two versions disagree on the "
    "same case. In a simple yes-or-no calculation, the chance of finding it is about 71% if they "
    "disagree on half of the cases, and about 53% if they disagree on three quarters.",
    "If no false Verified result appears in 56 cases, the true rate for cases like these could "
    "still be about 5%. With 15 cases it could be 18%.",
    "The cases are made up and chosen by us. They are not a random sample of real failures, so "
    "these numbers say nothing about the error rate on real APIs.",
)


def as_number(value: bool | None) -> Value:
    return None if value is None else float(value)


def summary_of(plan: Plan, records: Sequence[Record], ended: str | None) -> dict[str, Any]:
    """Every number in the report. `ended` says why the runs stopped early, if they did."""
    finished = [each for each in records if each.state == "finished"]
    slots = Counter((each.repeat, each.case, each.version) for each in finished)
    missing = [slot for slot in plan.slots() if slot not in slots]
    is_complete = not missing
    kinds = {each.case: each.kind for each in finished}
    drawn = draw_cases(kinds) if is_complete else []
    return {
        "is_complete": is_complete,
        "ended": ended,
        "missing": missing,
        "failed": [
            [each.repeat, each.case, each.version, each.failure or "The scoring program stopped."]
            for each in records
            if each.state != "finished"
        ],
        "cost": sum(each.cost for each in records) / 1_000_000,
        "seconds": sum(each.seconds for each in records),
        "costs_are_known": all(each.cost_is_known for each in records),
        "calls_without_usage": {
            version: sum(each.calls_without_usage for each in finished if each.version == version)
            for version in plan.versions
        },
        "averages": averages(plan, finished, drawn) if is_complete else None,
        "differences": differences(plan, finished, drawn) if is_complete else None,
        "by_kind": by_kind(plan, finished) if is_complete else None,
        "findings": {
            version: findings(finished, version) for version in plan.versions if version != 1
        },
        "found_by": Counter(
            each.score["found_by"] or "nobody" for each in finished if each.version == 3
        ),
        "search_differs": search_differs(finished),
        "stopped_runs": [
            [each.repeat, each.case, each.version, each.stop_reason]
            for each in finished
            if each.end == "stopped"
        ],
        "tokens": {
            version: sum((Counter(e.tokens) for e in finished if e.version == version), Counter())
            for version in plan.versions
            if version != 2
        },
    }


def case_means(records: Sequence[Record], version: Version, measure: Measure) -> dict[str, Value]:
    """The runs of each case are averaged first, because repeats are not new evidence."""
    values: dict[str, list[Value]] = {}
    for each in records:
        if each.version == version:
            values.setdefault(each.case, []).append(measure.of(each))
    return {case: mean(each) for case, each in values.items()}


def averages(
    plan: Plan, records: Sequence[Record], drawn: list[list[str]]
) -> dict[str, dict[Version, Estimate | None]]:
    return {
        measure.name: {
            version: estimate(case_means(records, version, measure), drawn)
            for version in plan.versions
        }
        for measure in MEASURES
    }


def differences(
    plan: Plan, records: Sequence[Record], drawn: list[list[str]]
) -> dict[tuple[Version, Version], dict[str, Estimate | None]]:
    """Between two versions, on the same drawn cases. The first measure is the main comparison."""
    return {
        (first, second): {
            measure.name: estimate(
                case_means(records, first, measure),
                drawn,
                against=case_means(records, second, measure),
            )
            for measure in MEASURES
        }
        for first, second in COMPARISONS
        if {first, second} <= {*plan.versions}
    }


def by_kind(plan: Plan, records: Sequence[Record]) -> dict[str, dict[Version, Value]]:
    return {
        kind: {
            version: mean(
                [*case_means([r for r in records if r.kind == kind], version, MAIN).values()]
            )
            for version in plan.versions
        }
        for kind in KINDS
        if any(each.kind == kind for each in records)
    }


def findings(records: Sequence[Record], version: Version) -> dict[str, Any]:
    """Every cause labelled Verified counts, in every kind of case."""
    own = [each for each in records if each.version == version]
    verified = sum(each.score["verified"] for each in own)
    false = sum(each.score["false_verified"] for each in own)
    return {
        "verified": verified,
        "false": false,
        "false_share": false / verified if verified else None,
        "cases_with_a_false_one": len({r.case for r in own if r.score["false_verified"]}),
        "false_could_not_be_removed": sum(r.score["false_could_not_be_removed"] for r in own),
    }


def search_differs(records: Sequence[Record]) -> list[str]:
    """Cases in which version 2 did not do the same each time. It has no AI, so it should."""
    seen: dict[str, set[str]] = {}
    for each in records:
        if each.version == 2:
            result = (each.end, each.stop_reason, each.answer, each.labels, each.requests)
            seen.setdefault(each.case, set()).add(repr(result))
    return sorted(case for case, results in seen.items() if len(results) > 1)


# --- How it is written


def markdown_of(plan: Plan, summary: dict[str, Any], model_name: str | None, date: str) -> str:
    versions = plan.versions
    names = [f"{version}. {VERSION_NAMES[version]}" for version in versions]
    most_time = "at most " if summary["failed"] else ""
    most_cost = "" if summary["costs_are_known"] else "at most "
    parts = [
        f"# Result of the {plan.case_set} cases",
        f"{date}. AI model: {model_name or 'none'}. {len(plan.cases)} cases, {plan.repeats} "
        f"repeats with each version. All runs together cost {most_cost}${summary['cost']:.2f} "
        f"and took {most_time}{summary['seconds'] / 60:.0f} minutes.",
    ]
    if not summary["is_complete"]:
        parts += [
            f"**Unfinished.** {summary['ended'] or 'The scoring program was stopped.'} "
            f"{len(summary['missing'])} of {len(plan.slots())} runs are missing, so there are no "
            "averages and no comparison.",
        ]
    else:
        parts += [
            "## Comparison",
            "The share of correct diagnoses is the main comparison. Each range holds the middle "
            f"95% of {DRAWS:,} draws of the cases within their kinds (seed {SEED}). A range that "
            "includes zero shows no clear difference.",
            table(
                [
                    "Difference",
                    *(
                        f"Version {a} minus version {b}"
                        for a, b in COMPARISONS
                        if (a, b) in summary["differences"]
                    ),
                ],
                [
                    [
                        measure.name,
                        *(
                            shown(each[measure.name], measure)
                            for each in summary["differences"].values()
                        ),
                    ]
                    for measure in MEASURES
                ],
            ),
            "## Averages",
            "The runs of each case are averaged first, and then the cases.",
            table(
                ["Measure", *names],
                [
                    [
                        measure.name,
                        *(shown(summary["averages"][measure.name][v], measure) for v in versions),
                    ]
                    for measure in MEASURES
                ],
            ),
            "## Correct diagnoses for each kind of fault",
            "There are only a few cases of each kind, so these are examples and not firm results.",
            table(
                ["Kind", *names],
                [
                    [kind, *(percent(values[version]) for version in versions)]
                    for kind, values in summary["by_kind"].items()
                ],
            ),
        ]
    parts += ["## Verified findings", *verified_findings(summary)]
    if 3 in versions:
        found = summary["found_by"]
        parts += [
            f"In the runs of version 3, the agent named a correct Verified cause {found['agent']} "
            f"times, and the search found one {found['search']} times. In {found['nobody']} runs "
            "there was none."
        ]
    parts += ["## The runs", *about_the_runs(summary)]
    if plan.case_set == "scoring":
        parts += [
            "## What these cases can show",
            "\n".join(f"- {each}" for each in LIMITS_OF_THE_SET),
        ]
    return "\n\n".join(parts) + "\n"


def verified_findings(summary: dict[str, Any]) -> list[str]:
    rows = [
        [
            f"{version}. {VERSION_NAMES[version]}",
            each["verified"],
            each["false"],
            NOT_APPLICABLE if each["false_share"] is None else percent(each["false_share"]),
            each["cases_with_a_false_one"],
            each["false_could_not_be_removed"],
        ]
        for version, each in summary["findings"].items()
    ]
    names = [
        *("Version", "Verified", "False", "False share", "Cases with a false one"),
        "Wrong “could not be removed”",
    ]
    parts = [
        "Every cause labelled Verified counts, not only the final one. A single AI prompt runs no "
        "tests, so it has none.",
        table(names, rows),
    ]
    if not any(each["false"] for each in summary["findings"].values()):
        parts.append("No false result was seen. This does not mean that they are impossible.")
    return parts


def about_the_runs(summary: dict[str, Any]) -> list[str]:
    lines = []
    if summary["search_differs"]:
        lines.append(
            "**To explain before this is published:** version 2 has no AI, but its results "
            f"differ between the repeats of {', '.join(summary['search_differs'])}."
        )
    for repeat, case, version, reason in summary["stopped_runs"]:
        lines.append(f"Version {version} stopped early at {case}, repeat {repeat}: {reason}")
    for repeat, case, version, failure in summary["failed"]:
        lines.append(
            f"The scoring program failed at version {version} of {case}, repeat {repeat}, so this "
            "run is in no average. Its full time is in the total above, and its highest cost too, "
            f"unless its real cost was confirmed by hand. The reason: {failure}"
        )
    for version, count in summary["calls_without_usage"].items():
        if count:
            lines.append(
                f"{count} AI calls of version {version} came back without a token count, so their "
                "tokens are missing. All costs here have their highest cost instead, or the real "
                "cost that was confirmed by hand."
            )
    for version, tokens in summary["tokens"].items():
        counts = ", ".join(f"{count:,} {name}" for name, count in sorted(tokens.items()))
        lines.append(f"Tokens of version {version}: {counts or 'none counted'}.")
    return ["\n".join(f"- {line}" for line in lines)] if lines else ["Nothing special happened."]


def shown(found: Estimate | None, measure: Measure) -> str:
    if found is None:
        return NOT_APPLICABLE
    write = percent if measure.is_share else plain
    return f"{write(found.average)} ({write(found.low)} to {write(found.high)})"


def percent(value: Value) -> str:
    return NOT_APPLICABLE if value is None else f"{value * 100:.1f}%"


def plain(value: float) -> str:
    return f"{value:,.2f}" if not value or abs(value) >= 0.1 else f"{value:.5f}"


def table(names: list[str], rows: list[list[Any]]) -> str:
    lines = [names, ["---"] * len(names), *rows]
    return "\n".join(f"| {' | '.join(map(str, line))} |" for line in lines)

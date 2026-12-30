"""Every number behind the averages: for each version, and for each case with each version.

The diagnosis and the tests are counted apart, because knowing a cause and proving it are different
things (docs/TESTING.md section 7.2). Each count says of how many runs it is.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from typing import Literal

from evaluation.averages import draw_cases, mean, percentile
from evaluation.one_run import VERSION_NAMES, Record
from evaluation.schedule import Plan
from evaluation.summary import NOT_APPLICABLE, table

LOOKS = ("compare_setups", "search_evidence", "find_past_cases")  # these tools send no request
TOKENS = ("input", "stored_5_minutes", "stored_1_hour", "reused", "output")

type Runs = Sequence[Record]


def outcome(run: Record) -> Literal["correct", "wrong", "unavailable"]:
    """Of the diagnosis. The scoring rule decides what is correct."""
    if run.score["correct_diagnosis"]:
        return "correct"
    named = run.answer["diagnosis"]
    # An empty list is an answer of the single prompt: none of these differences is the cause.
    return "unavailable" if named is None or (not named and run.version != 1) else "wrong"


def details_of(plan: Plan, records: Runs) -> str:
    finished = [each for each in records if each.state == "finished"]
    by_version = {v: [r for r in finished if r.version == v] for v in plan.versions}
    done = {(r.repeat, r.case, r.version) for r in finished}
    missing = Counter(slot[2] for slot in plan.slots() if slot not in done)
    failed = Counter(r.version for r in records if r.state != "finished")
    names = [f"{version}. {VERSION_NAMES[version]}" for version in plan.versions]

    def rows(*lines: tuple[str, Callable[[Runs], object]]) -> list[list[object]]:
        return [[name, *(of(runs) for runs in by_version.values())] for name, of in lines]

    parts = [
        "# Every version and every case",
        "All cases are made up, and the API is the practice API on this computer. These numbers "
        "are no validation with real failures of real APIs.",
        "## Diagnosis",
        "Whether the diagnosis is right, proven or not. If the cause is hidden at the provider, "
        "only naming none is right. Unavailable means that the run gave no answer. An AI prompt "
        "that wrongly says that no difference is the cause is wrong. Not firm means that the "
        "answer was not called certain.",
        table(
            ["Runs", *names],
            rows(
                ("Correct", lambda runs: share(runs, lambda r: outcome(r) == "correct")),
                ("Wrong", lambda runs: share(runs, lambda r: outcome(r) == "wrong")),
                ("Unavailable", lambda runs: share(runs, lambda r: outcome(r) == "unavailable")),
                ("Not firm", lambda runs: share(runs, lambda r: not r.score["is_firm"])),
                (
                    "Rightly not firm, of cases without proof",
                    lambda runs: scored_share(runs, "correct_no_firm_answer"),
                ),
            ),
        ),
        "## Verification",
        "What the tests proved, apart from the diagnosis above. One AI prompt runs no tests.",
        table(
            ["Findings", *names],
            rows(
                ("Causes labelled Verified", lambda runs: total(runs, "verified")),
                ("Falsely Verified", false_findings),
                (
                    "Runs with a correct one, of provable cases",
                    lambda runs: scored_share(runs, "has_correct_verified"),
                ),
            ),
        ),
        "## What it took",
        "A starting check sends the unchanged request. Every other request belongs to an "
        "experiment: the test itself, changing a setting, checking it and undoing it.",
        table(
            ["In all runs", *names],
            [
                *rows(("Finished runs", len)),
                ["Runs still missing", *(missing[version] for version in plan.versions)],
                ["Attempts that failed", *(failed[version] for version in plan.versions)],
                *rows(
                    ("Stopped early", lambda runs: sum(r.end == "stopped" for r in runs)),
                    ("AI calls", lambda runs: sum(r.ai_calls for r in runs)),
                    ("Refused by the provider", lambda runs: sum(r.refusals for r in runs)),
                    *((f"Tokens: {name}", counted(name)) for name in TOKENS),
                    ("Requests in starting checks", lambda runs: sum(map(checks, runs))),
                    (
                        "Requests in experiments",
                        lambda runs: sum(r.experiment_requests for r in runs),
                    ),
                    ("Agent asked to look something up", lambda runs: sum(map(looks, runs))),
                    (
                        "Agent asked for a test",
                        lambda runs: sum(r.tools.get("run_test", 0) for r in runs),
                    ),
                    ("Cost", lambda runs: dollars(sum(r.cost for r in runs))),
                    ("Minutes", lambda runs: f"{sum(r.seconds for r in runs) / 60:.1f}"),
                ),
            ],
        ),
        "## Requests for the same result",
        "Only cases in which the search without AI and whodiffit both proved a right cause, and "
        "only the runs that did. A run that proves nothing can be short, so it is no saving. The "
        "runs of a case are averaged first.",
        "Runs are missing, so nothing is compared." if missing else same_result(finished),
        "## Every case",
        "Each line holds all finished runs of one case with one version.",
        table(
            [
                *("Case", "Kind", "Version", "Runs", "Correct", "Wrong", "Unavailable"),
                *("Not firm", "Verified", "Falsely Verified", "Refused", "Stopped early"),
                *("AI calls", "Tokens in", "Tokens out", "Check requests"),
                *("Experiment requests", "Cost", "Seconds"),
            ],
            [
                case_row(runs)
                for case in plan.cases
                for version in plan.versions
                if (runs := [r for r in by_version[version] if r.case == case])
            ],
        ),
    ]
    return "\n\n".join(parts) + "\n"


def case_row(runs: Runs) -> list[object]:
    found = Counter(map(outcome, runs))
    return [
        *(runs[0].case, runs[0].kind, runs[0].version, len(runs)),
        *(found["correct"], found["wrong"], found["unavailable"]),
        sum(not r.score["is_firm"] for r in runs),
        *(total(runs, "verified"), total(runs, "false_verified")),
        *(sum(r.refusals for r in runs), sum(r.end == "stopped" for r in runs)),
        sum(r.ai_calls for r in runs),
        f"{sum(count for r in runs for name, count in r.tokens.items() if name != 'output'):,}",
        counted("output")(runs),
        *(sum(map(checks, runs)), sum(r.experiment_requests for r in runs)),
        *(dollars(sum(r.cost for r in runs)), f"{sum(r.seconds for r in runs):.0f}"),
    ]


def same_result(finished: Runs) -> str:
    proved: dict[str, dict[int, list[float]]] = {}
    for run in finished:
        if run.version != 1 and run.score["has_correct_verified"]:
            proved.setdefault(run.case, {}).setdefault(run.version, []).append(run.requests)
    both = {case: (mean(runs[2]), mean(runs[3])) for case, runs in proved.items() if len(runs) == 2}
    if not both:
        return "There is no such case."

    def saved(cases: Sequence[str]) -> float:
        search, agent = (sum(both[case][place] for case in cases) for place in (0, 1))
        return 1 - agent / search

    kinds = {run.case: run.kind for run in finished if run.case in both}
    drawn = sorted(map(saved, draw_cases(kinds)))
    low, high = (f"{percentile(drawn, each) * 100:.1f}%" for each in (0.025, 0.975))
    rows = [[case, *(f"{each:.1f}" for each in both[case])] for case in sorted(both)]
    return (
        table(["Case", "Requests of the search", "Requests of whodiffit"], rows)
        + f"\n\nIn these {len(both)} cases together, whodiffit sent {saved([*both]) * 100:.1f}% "
        f"fewer requests (95% range: {low} to {high}). Below zero means more requests."
    )


def share(runs: Runs, is_so: Callable[[Record], bool]) -> str:
    return f"{sum(map(is_so, runs))} of {len(runs)}"


def scored_share(runs: Runs, name: str) -> str:
    """Only of the runs to which the measure applies."""
    known = [r.score[name] for r in runs if r.score[name] is not None]
    return f"{sum(known)} of {len(known)}" if known else NOT_APPLICABLE


def total(runs: Runs, name: str) -> int | str:
    known = [r.score[name] for r in runs if r.score[name] is not None]
    return sum(known) if known else NOT_APPLICABLE


def false_findings(runs: Runs) -> str:
    verified = total(runs, "verified")
    return (
        NOT_APPLICABLE
        if verified == NOT_APPLICABLE
        else f"{total(runs, 'false_verified')} of {verified}"
    )


def counted(token: str) -> Callable[[Runs], str]:
    return lambda runs: f"{sum(r.tokens.get(token, 0) for r in runs):,}"


def checks(run: Record) -> int:
    return run.requests - run.experiment_requests


def looks(run: Record) -> int:
    return sum(run.tools.get(name, 0) for name in LOOKS)


def dollars(cost: int) -> str:
    return f"${cost / 1_000_000:.6f}"

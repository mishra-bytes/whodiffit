"""Scores one run against the listed answers and the rule of the fault (docs/TESTING.md 7.2).

It reads the saved report of a run, or the answer of the single prompt. It never reads what the AI
wrote about its own result.
"""

from dataclasses import asdict, dataclass
from typing import Any, Literal

from evaluation.practice_cases import Paths, PracticeCase

NONE: Paths = frozenset()  # "none of these differences"
HOPED = {"repair": "pass", "break": "target failure"}
CONTRADICTS = {"repair": "target failure", "break": "pass"}


@dataclass(frozen=True)
class FinalAnswer:
    """`diagnosis` and `repair` are None only if the single prompt gave no usable answer."""

    diagnosis: Paths | None
    repair: Paths | None
    is_firm: bool


@dataclass(frozen=True)
class Score:
    """One run. None means that the measure does not apply to this version or this case."""

    correct_diagnosis: bool
    correct_repair: bool
    diagnosis_with_extras: bool
    repair_with_extras: bool
    is_firm: bool
    correct_no_firm_answer: bool | None = None  # only for cases that cannot be proven
    verified: int | None = None
    false_verified: int | None = None
    has_correct_verified: bool | None = None  # only for cases that can be proven
    false_could_not_be_removed: int | None = None
    ideas: int | None = None  # that the agent suggested
    correct_first_idea: bool | None = None
    found_by: Literal["agent", "search"] | None = None

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


def final_answer(content: dict[str, Any], has_agent: bool) -> FinalAnswer:
    """The table in section 7.2, once for each column. `content` is the saved report."""
    causes = causes_of(content)
    diagnosis, is_firm = choose(content, causes, "break", has_agent)
    repair, _ = choose(content, causes, "repair", has_agent)
    return FinalAnswer(diagnosis, repair, is_firm)


def causes_of(content: dict[str, Any]) -> dict[int, Paths]:
    paths = {each["number"]: each["path"] for each in content["differences"]}
    return {
        cause["id"]: frozenset(paths[number] for number in cause["differences"])
        for cause in content["causes"]
    }


def choose(
    content: dict[str, Any], causes: dict[int, Paths], kind: str, has_agent: bool
) -> tuple[Paths, bool]:
    """The final answer of one column, and whether it is Verified."""
    # A test that was thrown out or not finished is no evidence, for or against a cause.
    tests = [
        test
        for test in content["tests"]
        if test["cause"] is not None and test["state"] == "finished" and test["is_valid"]
    ]
    contradicted = {
        causes[test["cause"]]
        for test in tests
        if test["kind"] == kind and test["result"] == CONTRADICTS[kind]
    }
    possible = [each for each in content["causes"] if causes[each["id"]] not in contradicted]
    verified = {each["id"] for each in possible if each["label"] == "Verified"}
    worked = {each["id"] for each in possible}
    rows = [
        [test for test in tests if test["cause"] in verified],
        [
            test
            for test in tests
            if test["cause"] in worked and test["kind"] == kind and test["result"] == HOPED[kind]
        ],
    ]
    for row in rows:
        if row:
            latest = max(row, key=lambda test: test["id"])
            return causes[latest["cause"]], latest["cause"] in verified
    if has_agent:
        suggested = [
            each["id"]
            for each in possible
            if each["suggested_by"] == "agent" and each["label"] != "Ruled out"
        ]
        if suggested:
            return causes[max(suggested)], False
    return NONE, False


def score_answer(practice: PracticeCase, final: FinalAnswer) -> Score:
    """What all three versions are scored on."""
    answer = practice.answer
    return Score(
        # If the cause is hidden at the provider, only "none" is right. But then no repair is.
        correct_diagnosis=final.diagnosis in (answer.causes or {NONE}),
        correct_repair=final.repair in answer.repairs,
        diagnosis_with_extras=has_extras(final.diagnosis, answer.causes),
        repair_with_extras=has_extras(final.repair, answer.repairs),
        is_firm=final.is_firm,
        correct_no_firm_answer=None if answer.can_be_proven else not final.is_firm,
    )


def has_extras(given: Paths | None, listed: frozenset[Paths]) -> bool:
    return given is not None and given not in listed and any(each < given for each in listed)


def score_findings(
    practice: PracticeCase, content: dict[str, Any], final: FinalAnswer, has_agent: bool
) -> Score:
    """The same, and what the tests of versions 2 and 3 really proved."""
    causes = causes_of(content)
    verified = [each for each in content["causes"] if each["label"] == "Verified"]
    correct = [each for each in verified if is_proof(practice, causes[each["id"]])]
    suggested = sorted(each["id"] for each in content["causes"] if each["suggested_by"] == "agent")
    more: dict[str, Any] = {}
    if has_agent:
        more = {
            "ideas": len(suggested),
            "correct_first_idea": bool(suggested)
            and causes[suggested[0]] in practice.answer.causes,
            # Making a set smaller comes later, so it does not count as finding it.
            "found_by": min(correct, key=lambda each: each["id"])["suggested_by"]
            if correct
            else None,
        }
    return Score(
        **score_answer(practice, final).as_json()
        | {
            "verified": len(verified),
            "false_verified": len(verified) - len(correct),
            "has_correct_verified": bool(correct) if practice.answer.can_be_proven else None,
            "false_could_not_be_removed": sum(
                each["smaller_sets"] == "rejected"
                and could_be_smaller(practice, causes[each["id"]], content)
                for each in verified
            ),
        }
        | more
    )


def is_proof(practice: PracticeCase, changed: Paths) -> bool:
    return practice.repairs(changed) and practice.breaks(changed)


def could_be_smaller(practice: PracticeCase, changed: Paths, content: dict[str, Any]) -> bool:
    """By the rule of the fault. Settings that always change together are one unit."""
    paths = {each["number"]: each["path"] for each in content["differences"]}
    groups = [frozenset(paths[number] for number in group) for group in content["groups"]]
    units = [each for each in groups if each <= changed]
    units += [frozenset([path]) for path in changed if not any(path in each for each in groups)]
    return any(is_proof(practice, changed - unit) for unit in units)

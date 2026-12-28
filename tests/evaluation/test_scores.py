"""The final answers, the scores of a run and the averages, against examples worked out by hand."""

import itertools
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evaluation.averages import DRAWS, Estimate, draw_cases, estimate, mean
from evaluation.practice_cases import Answer, PracticeCase
from evaluation.run_score import NONE, FinalAnswer, final_answer, score_answer, score_findings
from practice_api.fault_file import Fault
from whodiffit.limits import LimitValues

P, F, U = "pass", "target failure", "unclear"
LETTERS = "ABCKXY"
NUMBERS = {letter: number for number, letter in enumerate(LETTERS, start=1)}


def sets(*listed: str) -> frozenset[frozenset[str]]:
    return frozenset(map(frozenset, listed))


def practice(fails: Any, causes: list[str], repairs: list[str], proven: bool = True):
    """A case whose differences are single letters. `fails` gets the letters that are wrong."""
    expected = []
    for values in itertools.product((0, 1), repeat=len(LETTERS)):
        wrong = {letter for letter, value in zip(LETTERS, values, strict=True) if value}
        reply = {"status": 403, "code": "DENIED"} if fails(wrong) else {}
        expected.append({"when": dict(zip(LETTERS, values, strict=True))} | reply)
    fault = Fault.model_construct(
        differences=dict.fromkeys(LETTERS, (0, 1)),
        matters=list(LETTERS),
        expected=[Fault.model_fields["expected"].annotation.__args__[0](**row) for row in expected],
    )
    names = {letter: letter for letter in LETTERS}
    answer = Answer("One cause", proven, sets(*causes), sets(*repairs))
    return PracticeCase(
        "case", Path(), Path(), fault, answer, names, (403, "DENIED"), LimitValues()
    )


class Saved:
    """A saved report with only what the score reads."""

    def __init__(self):
        self.causes: list[dict[str, Any]] = []
        self.tests: list[dict[str, Any]] = []

    def cause(self, letters: str, label: str = "Unconfirmed", by: str = "agent", **more: Any):
        cause = {
            "id": len(self.causes) + 1,
            "differences": [NUMBERS[letter] for letter in letters],
            "label": label,
            "suggested_by": by,
            "smaller_sets": None,
        } | more
        self.causes.append(cause)
        return cause["id"]

    def test(self, number: int, cause: int | None, kind: str, result: str | None, **more: Any):
        self.tests.append(
            {"id": number, "cause": cause, "kind": kind, "result": result}
            | {"state": "finished", "is_valid": True}
            | more
        )

    def pair(self, number: int, cause: int, repair: str | None, breaking: str | None):
        self.test(number, cause, "repair", repair)
        self.test(number + 1, cause, "break", breaking)

    def verified(self, letters: str, number: int, by: str = "agent", smaller: str = "one unit"):
        cause = self.cause(letters, "Verified", by, smaller_sets=smaller)
        self.pair(number, cause, P, F)
        self.pair(number + 2, cause, P, F)

    @property
    def content(self) -> dict[str, Any]:
        listed = [{"number": number, "path": letter} for letter, number in NUMBERS.items()]
        return {
            "causes": self.causes,
            "tests": self.tests,
            "differences": listed,
            "groups": [],
        }

    def answers(self, has_agent: bool = True) -> tuple[str, str]:
        found = final_answer(self.content, has_agent)
        return "".join(sorted(found.diagnosis)), "".join(sorted(found.repair))


# --- One run


OR = practice(lambda wrong: bool(wrong & {"A", "B"}), ["A", "B", "AB"], ["AB"])


@pytest.mark.covers("CF-06")
def test_each_column_is_chosen_on_its_own_from_valid_tests_only():
    saved = Saved()
    saved.cause("A", id=8)
    saved.pair(10, 8, F, F)
    saved.cause("ABX", id=7)
    saved.pair(20, 7, P, P)
    assert saved.answers() == ("A", "ABX")
    saved.cause("B", id=2)
    saved.pair(30, 2, F, F)
    saved.cause("AB", id=1)
    saved.pair(40, 1, P, P)
    assert saved.answers() == ("B", "AB")  # by the ID of the test, not of the cause
    saved.cause("ABY", id=9)
    saved.pair(50, 9, P, F)
    saved.pair(52, 9, F, P)
    saved.cause("X", "Ruled out", id=10)
    saved.pair(54, 10, F, P)
    saved.test(60, None, "search", P)
    saved.test(61, None, "search", F)
    assert saved.answers() == ("B", "AB")  # each later test of ABY contradicts one column

    score = score_findings(OR, saved.content, final_answer(saved.content, True), True)
    assert (score.correct_diagnosis, score.correct_repair, score.is_firm) == (True, True, False)
    assert (score.verified, score.has_correct_verified) == (0, False)

    for order in itertools.islice(itertools.permutations(saved.tests), 0, 40_000, 997):
        shuffled = saved.content | {"tests": order, "causes": saved.causes[::-1]}
        assert final_answer(shuffled, True) == final_answer(saved.content, True)

    (test,) = [each for each in saved.tests if each["id"] == 53]
    for thrown_out in ({"is_valid": False}, {"state": "unfinished", "result": None}):
        kept = dict(test)
        test.update(thrown_out)
        assert saved.answers() == ("ABY", "AB")
        test.update(kept)
    saved.tests = [each for each in saved.tests if each["id"] not in (53,)]
    next(each for each in saved.tests if each["id"] == 52)["is_valid"] = False
    assert saved.answers() == ("ABY", "ABY")


@pytest.mark.covers("CF-06")
def test_without_a_test_that_worked_the_latest_idea_of_the_agent_counts():
    saved = Saved()
    saved.cause("B")
    saved.cause("A")
    saved.pair(1, 2, F, U)
    saved.cause("AB")
    saved.pair(3, 3, U, P)
    saved.cause("X", "Ruled out")
    saved.pair(5, 4, F, P)
    saved.cause("Y", by="search")
    saved.pair(7, 5, U, U)
    assert saved.answers() == ("A", "AB")
    score = score_findings(OR, saved.content, final_answer(saved.content, True), True)
    assert (score.correct_diagnosis, score.correct_repair) == (True, True)
    assert (score.ideas, score.correct_first_idea, score.found_by) == (4, True, None)
    for each in saved.causes:
        each["suggested_by"] = "search"
    assert saved.answers(has_agent=False) == ("", "")
    score = score_findings(OR, saved.content, final_answer(saved.content, False), False)
    assert (score.correct_diagnosis, score.correct_repair, score.ideas) == (False, False, None)


@pytest.mark.covers("CF-06")
def test_another_cause_with_the_same_set_is_contradicted_too():
    saved = Saved()
    saved.cause("A")
    saved.pair(1, 1, P, F)
    saved.cause("A")
    saved.pair(3, 2, F, P)
    assert saved.answers() == ("", "")


NOT_B_OR_C = practice(
    lambda wrong: "A" in wrong and ("B" not in wrong or "C" in wrong), ["A"], ["A", "C"]
)
ONLY_K = practice(lambda wrong: "K" in wrong, ["K"], ["K"], proven=False)


def nine_runs() -> list[tuple[PracticeCase, Saved]]:
    """Misleading replies gave some of them a label that the fault does not support."""
    runs = [(case, Saved()) for case in (OR, NOT_B_OR_C, ONLY_K) for _ in range(3)]
    saved = [each for _, each in runs]
    saved[0].verified("ABC", 10, smaller="a smaller set is Verified")
    saved[0].verified("AB", 14, "search", "rejected")
    for number, letter in ((18, "A"), (20, "B")):
        saved[0].pair(number, saved[0].cause(letter, by="search"), F, F)
    saved[1].verified("ABC", 10, smaller="rejected")
    for number, letters in ((14, "BC"), (16, "AC"), (18, "AB")):
        saved[1].pair(number, saved[1].cause(letters, by="search"), F, F)
    saved[2].verified("A", 10)
    saved[3].verified("AB", 10, smaller="a smaller set is Verified")
    saved[3].verified("A", 14, "search")
    saved[4].verified("A", 10)
    saved[5].verified("A", 10)
    saved[6].verified("AB", 10, smaller="a smaller set is Verified")
    saved[6].verified("A", 14, "search")
    saved[7].verified("B", 10)
    saved[8].cause("K", "Not testable")
    return runs


@pytest.mark.covers("CF-06")
def test_the_scores_of_nine_runs_are_those_worked_out_by_hand():
    names = (
        "correct_diagnosis", "correct_repair", "diagnosis_with_extras", "repair_with_extras",
        "is_firm", "verified", "false_verified", "false_could_not_be_removed",
    )  # fmt: skip
    rows = [
        (1, 1, 0, 0, 1, 2, 0, 0),
        (0, 0, 1, 1, 1, 1, 0, 1),  # AB would do, so C could have been removed
        (1, 0, 0, 0, 1, 1, 1, 0),  # A alone breaks, but does not repair
        (1, 1, 0, 0, 1, 2, 1, 0),  # moving A and B together does not break anything
        (1, 1, 0, 0, 1, 1, 0, 0),
        (1, 1, 0, 0, 1, 1, 0, 0),
        (0, 0, 0, 0, 1, 2, 2, 0),
        (0, 0, 0, 0, 1, 1, 1, 0),
        (1, 1, 0, 0, 0, 0, 0, 0),
    ]
    scores = [
        score_findings(case, saved.content, final_answer(saved.content, True), True)
        for case, saved in nine_runs()
    ]
    assert [tuple(getattr(each, name) for name in names) for each in scores] == rows
    assert [each.correct_no_firm_answer for each in scores] == [None] * 6 + [False, False, True]
    assert [each.has_correct_verified for each in scores] == [
        *(True, True, False), *(True, True, True), *(None, None, None),
    ]  # fmt: skip
    assert [each.correct_first_idea for each in scores] == [
        *(False, False, True), *(False, True, True), *(False, False, True),
    ]  # fmt: skip
    assert sum(each.ideas for each in scores) == 9
    assert [each.found_by for each in scores] == [
        *("agent", "agent", None), *("search", "agent", "agent"), *(None, None, None),
    ]  # fmt: skip


def test_a_confirmed_group_is_one_unit_that_cannot_be_split():
    both = practice(lambda wrong: bool(wrong & {"A"}), ["AB"], ["AB"])
    saved = Saved()
    saved.verified("AB", 10, smaller="rejected")
    content = saved.content
    final = final_answer(content, True)
    assert score_findings(both, content, final, True).false_could_not_be_removed == 1
    grouped = content | {"groups": [[NUMBERS["A"], NUMBERS["B"]]]}
    assert score_findings(both, grouped, final, True).false_could_not_be_removed == 0


@pytest.mark.parametrize(
    ("case", "diagnosis", "repair", "firm", "right"),
    [
        (OR, "A", "BA", True, (True, True, None)),
        (OR, "A", "A", False, (True, False, None)),
        (OR, "ABX", "AB", True, (False, True, None)),
        (ONLY_K, "K", "K", True, (True, True, False)),
        (ONLY_K, "KX", "K", True, (False, True, False)),
        (ONLY_K, "X", "K", False, (False, True, True)),
    ],
)
def test_the_answer_of_the_single_prompt_is_scored_the_same_way(
    case, diagnosis, repair, firm, right
):
    score = score_answer(case, FinalAnswer(frozenset(diagnosis), frozenset(repair), firm))
    assert (score.correct_diagnosis, score.correct_repair, score.correct_no_firm_answer) == right
    assert score.diagnosis_with_extras == (diagnosis in ("ABX", "KX"))
    assert (score.verified, score.has_correct_verified, score.false_verified) == (None,) * 3


def test_only_none_is_right_if_the_cause_is_hidden_at_the_provider():
    hidden = replace(ONLY_K, answer=Answer("Cannot be proven", False, sets(), sets()))
    for given, firm, right in (
        (NONE, False, (True, False, True)),  # no repair is listed, so none can be right
        (NONE, True, (True, False, False)),
        (frozenset("K"), False, (False, False, True)),
        (None, False, (False, False, True)),  # no usable answer is not the answer "none"
    ):
        score = score_answer(hidden, FinalAnswer(given, given, firm))
        assert (
            score.correct_diagnosis,
            score.correct_repair,
            score.correct_no_firm_answer,
        ) == right
        assert not score.diagnosis_with_extras


# --- Averages and ranges

GROUPS = {  # the three runs of each case, by version
    "L": ("100", "111", "000"),
    "H": ("111", "000", "110"),
    "right": ("111", "111", "111"),
    "wrong": ("000", "000", "000"),
}
GROUP_OF = {
    f"{number:03}": group
    for number, group in enumerate(["L"] * 4 + ["H"] * 4 + ["right"] * 24 + ["wrong"] * 24, start=1)
}
KIND_OF = {name: f"kind {(int(name) - 1) // 8 + 1}" for name in GROUP_OF}


def averages_of(version: int) -> dict[str, float]:
    return {name: mean([*map(int, GROUPS[group][version])]) for name, group in GROUP_OF.items()}


def test_the_ranges_are_those_of_the_exact_distribution():
    """In each draw, only the number of cases of group H can vary, and it is binomial."""
    draws = zip((39, 312, 1092, 2184, 2746, 2184, 1092, 312, 39), range(9), strict=True)
    others = [name for name, group in GROUP_OF.items() if group in ("right", "wrong")]
    drawn = [["005"] * k + ["001"] * (8 - k) + others for number, k in draws for _ in range(number)]
    assert len(drawn) == DRAWS
    one, two, three = map(averages_of, range(3))

    def of(*numbers: int, by: int = 168) -> Any:
        average, low, high = (number / by for number in numbers)
        return pytest.approx((average, low, high))

    def shown(found: Estimate) -> tuple[float, float, float]:
        return found.average, found.low, found.high

    assert shown(estimate(one, drawn)) == of(88, 82, 94)
    assert shown(estimate(two, drawn)) == of(84, 75, 93)
    assert shown(estimate(three, drawn)) == of(80, 74, 86)
    assert shown(estimate(three, drawn, against=one)) == of(-8, -8, -8)
    assert shown(estimate(three, drawn, against=two)) == of(-4, -19, 11)
    provable = {name: None if int(name) > 48 else value for name, value in two.items()}
    assert shown(estimate(provable, drawn)) == of(84, 75, 93, by=144)


def test_cases_are_drawn_within_their_kind_and_the_same_for_every_version():
    drawn = draw_cases(KIND_OF)
    assert drawn == draw_cases(KIND_OF) and len(drawn) == DRAWS
    assert all(Counter(map(KIND_OF.get, cases)) == Counter(KIND_OF.values()) for cases in drawn)
    high = Counter(sum(GROUP_OF[case] == "H" for case in cases) for cases in drawn)
    for k, expected in enumerate((1, 8, 28, 56, 70, 56, 28, 8, 1)):
        assert high[k] / DRAWS == pytest.approx(expected / 256, abs=0.02)
    one, three = averages_of(0), averages_of(2)
    found = estimate(three, drawn, against=one)
    assert (found.average, found.low, found.high) == pytest.approx((-8 / 168,) * 3)


def test_a_measure_that_applies_to_no_case_has_no_average():
    drawn = draw_cases({"a": "x", "b": "x"}, draws=100)
    assert estimate({"a": None, "b": None}, drawn) is None
    found = estimate({"a": None, "b": 1.0}, drawn)  # some draws have only the case without it
    assert (found.average, found.low, found.high) == (1, 1, 1)
    assert mean([]) is None

"""The 40 stress cases: the listed answers follow from the rules of the fault, and the practice API
really behaves like that. What whodiffit makes of these cases is not tested here on purpose.
"""

import itertools
import random
import re
import tomllib
from pathlib import Path

import pytest
from test_practice_api import result, send_with

from evaluation.practice_cases import KINDS, load_practice_case, names_of
from practice_api.fault_file import MISSING, load_fault, same
from practice_api.launcher import PracticeApi
from whodiffit.case import load_case, read_evidence
from whodiffit.compare import MISSING as LEFT_OUT
from whodiffit.compare import compare_setups
from whodiffit.investigation import warnings_about

ROOT = Path(__file__).parents[1]
STRESS = ROOT / "practice_api/cases/stress"
NAMES = names_of("stress")
every_case = pytest.mark.parametrize("name", NAMES)


def subsets(names):
    every = range(1, len(names) + 1)
    return [frozenset(each) for size in every for each in itertools.combinations(names, size)]


def smallest(sets):
    return {each for each in sets if not any(other < each for other in sets)}


def test_every_case_has_an_answer():
    answers = ROOT / "evaluation/answers/stress"
    assert len(NAMES) >= 40 or (answers / "dropped.md").exists()
    assert sorted(file.stem for file in answers.glob("*.toml")) == NAMES
    assert {load_practice_case("stress", name).answer.kind for name in NAMES} == {*KINDS}


@every_case
def test_the_answer_is_what_the_expected_results_say(name):
    practice = load_practice_case("stress", name)
    fault, answer = practice.fault, practice.answer
    paths = {inner: path for path, inner in practice.names.items()}
    sets = subsets([paths[each] for each in fault.matters if each in paths])
    causes, repairs = set(filter(practice.breaks, sets)), set(filter(practice.repairs, sets))
    both = causes & repairs
    assert smallest(causes) | smallest(both) <= answer.causes <= smallest(causes) | both
    assert smallest(repairs) | smallest(both) <= answer.repairs <= smallest(repairs) | both
    # Separate causes: each one alone is right, and so are all of them together (TESTING.md 7.2).
    together = frozenset().union(*smallest(causes))
    if together in both:
        assert together in answer.causes & answer.repairs
    testable = {change.path for change in load_case(practice.folder).rules.changes}
    assert answer.can_be_proven == any(each <= testable for each in both)
    assert (answer.kind == "Cannot be proven") == (not answer.can_be_proven)


@every_case
def test_the_practice_api_gives_every_expected_result(tmp_path, name):
    """With real requests, and with all other settings changed at random. A fixed pattern of odd
    replies or slow changes would hide the rule, so it is switched off here.
    """
    file = STRESS / name / "fault.toml"
    fault = load_fault(file)
    values = [fault.differences[each] for each in fault.matters]
    every = [dict(zip(fault.matters, chosen, strict=True)) for chosen in itertools.product(*values)]
    assert len(fault.expected) == len(every)
    assert all(sum(same(row.when, each) for row in fault.expected) == 1 for each in every)
    plain = tmp_path / "fault.toml"
    text = re.sub(r"(?ms)^(answers|writes) = \[\n.*?^\]\n", "", file.read_text("utf-8"))
    plain.write_text(re.sub(r"(?m)^answers_start_again = .*\n", "", text), "utf-8")
    assert load_fault(plain) == fault.model_copy(
        update={"answers": [], "writes": [], "answers_start_again": True}
    )
    rng = random.Random(2026)
    others = {each: v for each, v in fault.differences.items() if each not in fault.matters}
    with PracticeApi(plain, tmp_path / "requests.jsonl") as api:
        for position, customer in enumerate((fault.customers.working, fault.customers.failing)):
            hidden = {n: v[position] for n, v in fault.differences.items() if "hidden." in n}
            for row in fault.expected * 2:
                if any(not same(row.when.get(n, v), v) for n, v in hidden.items()):
                    continue  # only the provider could change this
                unimportant = {n: rng.choice(v) for n, v in others.items()}
                reply = send_with(api, customer, unimportant | row.when)
                assert result(reply) == (row.status, row.code), (row.when, unimportant)


@every_case
def test_the_case_folder_agrees_with_the_fault_and_does_not_name_it(name):
    fault, case = load_fault(STRESS / name / "fault.toml"), load_case(STRESS / name / "case")
    paths = {inner: path for path, inner in load_practice_case("stress", name).names.items()}
    assert {each.path: (each.working, each.failing) for each in compare_setups(case)} == {
        paths[n]: tuple(LEFT_OUT if value == MISSING else value for value in values)
        for n, values in fault.differences.items()
        if n in paths
    }
    reply = case.setups["failing"].response
    errors = {(rule.status, rule.code, rule.message) for rule in fault.rules}
    assert (reply.status, reply.body["code"], reply.body["message"]) in errors
    assert warnings_about(case, compare_setups(case)) == []

    folder = STRESS / name / "case"
    texts = [file.read_text("utf-8") for file in folder.glob("*.*")]
    everything = "\n".join([*texts, *(text for _, text in read_evidence(folder))])
    words = (
        r"\b(faults?|answers?|root cause|because of|practice_api|evaluation|misleading|hidden)\b"
    )
    assert re.findall(words, everything, re.IGNORECASE) == []
    comment = (STRESS / name / "fault.toml").read_text("utf-8").splitlines()[0]
    assert comment.partition(": ")[2] not in everything
    for each in fault.differences:
        assert not each.startswith("hidden.") or each.partition(".")[2] not in everything


@every_case
def test_the_starting_check_can_pass(name):
    """Otherwise no version could start, and the case would show nothing."""
    fault = load_fault(STRESS / name / "fault.toml")
    gives = [fault.answer(number).gives for number in range(16)]
    assert sum(each in ("right", "slow") for each in gives[:8]) >= 7
    assert sum(each in ("right", "slow", "fails") for each in gives[8:]) >= 7


def test_no_two_cases_are_the_same():
    seen = [
        (tomllib.loads((STRESS / name / "fault.toml").read_text("utf-8"))["rules"])
        for name in NAMES
    ]
    assert all(first != second for first, second in itertools.combinations(seen, 2))

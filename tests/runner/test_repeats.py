"""The fixed repeat rules in docs/TEST_ENGINE.md section 4."""

import json

import pytest
from started_case import StartedCase

from whodiffit.case import CaseError
from whodiffit.runner.repeats import RULES, settled

KINDS = {"P": "pass", "T": "target failure", "U": "unclear", None: None}


def test_the_rules_are_the_approved_ones():
    assert RULES == {
        "start": {"needed": 7, "most": 8},
        "search": {"lead": 2, "most": 9},
        "unchanged": {"lead": 3, "most": 9},
        "test": {"lead": 3, "most": 9},
        "rounds": 2,
    }


@pytest.mark.parametrize(
    ("rule", "readings", "result"),
    [
        ("search", "P", None),
        ("search", "PP", "P"),
        ("search", "PTPP", "P"),
        ("test", "PP", None),
        ("test", "PPP", "P"),
        ("test", "TTT", "T"),
        ("test", "UUU", "U"),
        ("test", "PTPP", None),
        ("test", "PTPPP", "P"),
        ("test", "PTUPP", None),  # leads each of the others by 2
        ("test", "PTUPPP", "P"),
        ("test", "PTPTPTPT", None),
        ("test", "PTPTPTPTP", "U"),  # nothing leads by enough after the most readings
        ("test", "PTPTPTPPP", "P"),
        ("start", "PPPPPPP", None),
        ("start", "PPPPPPPP", "P"),
        ("start", "PPPTPPPP", "P"),
        ("start", "PPPTPUPP", "U"),
        ("start", "TTTTTTTT", "T"),
    ],
)
def test_when_a_condition_settles(rule, readings, result):
    assert settled([KINDS[each] for each in readings], RULES[rule]) == KINDS[result]


def test_the_rules_are_saved_with_the_case_and_cannot_be_set_there(database, start, tmp_path):
    started = start("http://127.0.0.1:9")
    (case,) = database.select("cases", id=started.case_id)
    assert json.loads(case["rules_json"].text)["repeat_rules"] == RULES
    for name in ("repeat_rules", "rounds"):
        with pytest.raises(CaseError):
            StartedCase(
                tmp_path / name,
                database,
                "http://127.0.0.1:9",
                change=lambda text, name=name: f"{name} = 1\n{text}",
            )

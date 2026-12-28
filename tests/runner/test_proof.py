"""Labels, worked out from saved rows only (docs/TEST_ENGINE.md section 6)."""

import ast
from itertools import product
from pathlib import Path

import pytest
from table_api import TableApi, save_tests, with_headers

from whodiffit.runner.proof import set_label, work_out

NOWHERE = "http://127.0.0.1:9"
P, T, U = "pass", "target failure", "unclear"


@pytest.fixture
def saved(start):
    """A case with one cause, and no test yet."""
    started = start(NOWHERE, **with_headers("a", "b"))
    started.cause = TableApi(started, lambda bad: P).cause("a")
    return started


def id_of(started, kind, number):
    found = started.database.select("tests", cause_id=started.cause, kind=kind, round=number)
    return found[0]["id"]


@pytest.mark.covers("TE-06")
@pytest.mark.parametrize(
    ("repair", "breaks", "label", "words"),
    [
        (P, T, "Unconfirmed", "round 2 did not run"),
        (T, P, "Ruled out", "did not affect the target failure in either direction"),
        (P, P, "Unconfirmed", "It repairs the failing setup. It does not break the working one."),
        (T, T, "Unconfirmed", "It breaks the working setup. It does not repair the failing one."),
        (U, P, "Unconfirmed", "The repair test finished, but its result is unclear."),
        (T, U, "Unconfirmed", "The break test finished, but its result is unclear."),
        (U, U, "Unconfirmed", "unclear"),
    ],
)
def test_the_label_after_round_1(saved, repair, breaks, label, words):
    save_tests(saved, saved.cause, repair_1=repair, break_1=breaks)
    found = work_out(saved.database, saved.cause)
    assert found[0] == label and words in found[1]


@pytest.mark.covers("TE-09", "Rule 6")
def test_only_four_good_tests_are_verified(start, database):
    """Every combination of results. Once round 2 has begun, nothing can be Ruled out."""
    started = start(NOWHERE, **with_headers("a", "b"))
    api = TableApi(started, lambda bad: P)
    cause = api.cause("a")
    names = ("repair_1", "break_1", "repair_2", "break_2")
    save_tests(started, cause, **dict.fromkeys(names, P))
    tests = {
        f"{test['kind']}_{test['round']}": test["id"]
        for test in database.select("tests", cause_id=cause)
    }
    readings = {
        name: [row["id"] for row in database.select("requests", test_id=test, purpose="test")]
        for name, test in tests.items()
    }
    for results in product((P, T, U), repeat=4):
        with database.transaction():
            for name, result in zip(names, results, strict=True):
                database.update("tests", tests[name], result=result)
                for row in readings[name]:
                    database.update("requests", row, result=result)
        label, _ = work_out(database, cause)
        assert label == ("Verified" if results == (P, T, P, T) else "Unconfirmed"), results


@pytest.mark.covers("Rule 6")
@pytest.mark.parametrize("kind", ["repair", "break"])
@pytest.mark.parametrize("number", [1, 2])
@pytest.mark.parametrize(
    "spoiled",
    [
        {"valid": 0, "invalid_reason": "The setup changed."},
        {"valid": None},
        {"state": "unfinished"},
        {"state": "running"},
        {"result": None},
        {"result": U},
        {"cause_id": None},
    ],
    ids=str,
)
def test_a_test_that_was_thrown_out_or_not_finished_proves_nothing(saved, kind, number, spoiled):
    good = {"repair_1": P, "break_1": T, "repair_2": P, "break_2": T}
    save_tests(saved, saved.cause, **good)
    assert work_out(saved.database, saved.cause)[0] == "Verified"
    test = id_of(saved, kind, number)
    if "cause_id" in spoiled:
        spoiled = {"cause_id": TableApi(saved, lambda bad: P).cause("b")}
    saved.database.update("tests", test, **spoiled)
    label, reason = work_out(saved.database, saved.cause)
    assert label == "Unconfirmed"
    assert f"The {kind} test" in reason


@pytest.mark.covers("Rule 6")
@pytest.mark.parametrize("spoiled", ["before", "test", "after", "too few", "still changed"])
def test_a_result_that_its_saved_requests_do_not_support_proves_nothing(saved, spoiled):
    """So a mistake in the part that runs tests cannot make a cause Verified."""
    save_tests(saved, saved.cause, repair_1=P, break_1=T, repair_2=P, break_2=T)
    database, test = saved.database, id_of(saved, "break", 2)
    if spoiled == "still changed":
        database.insert(
            "changes",
            test_id=test,
            setup_id=saved.setup_ids["working"],
            kind="created_item",
            target="{}",
            made_by="engine",
            state="unknown",
            undo_steps=saved.access.hider.hide("{}"),
            reserve_requests=1,
            reserve_seconds=1,
            updated_at=1.0,
            updated_clock=1.0,
        )
    else:
        purpose = "test" if spoiled == "too few" else spoiled
        row = database.select("requests", test_id=test, purpose=purpose)[0]
        database.update("requests", row["id"], result=None if spoiled == "too few" else U)
    label, reason = work_out(database, saved.cause)
    assert label == "Unconfirmed"
    assert "Round 2: The break test is not valid" in reason


@pytest.mark.covers("TE-12")
def test_a_label_is_worked_out_again_from_the_file_alone(start, database):
    started = start(NOWHERE, **with_headers("a", "b"))
    cause = TableApi(started, lambda bad: P).cause("a")
    save_tests(started, cause, repair_1=P, break_1=T, repair_2=P, break_2=T)
    assert set_label(database, cause) == "Verified"
    (row,) = database.select("causes", id=cause)
    tests = {(t["kind"], t["round"]): t["id"] for t in database.select("tests", cause_id=cause)}
    assert len(tests) == 4
    assert row["repair_test_id"] == tests["repair", 2]
    assert row["break_test_id"] == tests["break", 2]
    before = started.everything_saved()
    assert work_out(database, cause) == (row["label"], row["label_reason"])
    assert started.everything_saved() == before


def test_the_saved_rules_are_used_and_not_the_ones_of_today(saved, monkeypatch):
    save_tests(saved, saved.cause, repair_1=P, break_1=T, repair_2=P, break_2=T)
    monkeypatch.setattr("whodiffit.runner.repeats.RULES", {"rounds": 9})
    assert work_out(saved.database, saved.cause)[0] == "Verified"


@pytest.mark.parametrize(
    ("testable", "label"), [(("a", "b"), "Unconfirmed"), (("b",), "Not testable")]
)
def test_not_run_is_not_the_same_as_not_testable(start, testable, label):
    started = start(NOWHERE, **with_headers("a", "b", testable=testable))
    cause = TableApi(started, lambda bad: P).cause("a")
    found = work_out(started.database, cause)
    assert found[0] == label
    assert found[1].startswith("Not run.") == (label == "Unconfirmed")


def test_only_the_proof_writes_a_label():
    """Looks for the columns of a label in every other file of the program."""
    source = Path(__file__).parents[2] / "whodiffit"
    columns = {"label", "label_reason", "repair_test_id", "break_test_id"}
    writers = set()
    for file in source.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.Call):
                named = {keyword.arg for keyword in node.keywords}
                named |= {
                    key.value
                    for keyword in node.keywords
                    if keyword.arg is None and isinstance(keyword.value, ast.Dict)
                    for key in keyword.value.keys
                    if isinstance(key, ast.Constant)
                }
                if named & columns:
                    writers.add(file.relative_to(source).as_posix())
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "update causes" in node.value.lower() or "into causes" in node.value.lower():
                    writers.add(file.relative_to(source).as_posix())
    assert writers == {"runner/proof.py"}


def test_the_reason_has_no_case_data(saved):
    save_tests(saved, saved.cause, repair_1=P, break_1=T, repair_2=P, break_2=T)
    _, reason = work_out(saved.database, saved.cause)
    assert not any(word in reason for word in ("x-a", "good", "bad", "cust"))


def test_rounds_in_the_wrong_order_are_not_verified(saved):
    """The two tests of one kind must be apart in time."""
    save_tests(saved, saved.cause, repair_1=P, repair_2=P, break_1=T, break_2=T)
    label, reason = work_out(saved.database, saved.cause)
    assert label == "Unconfirmed" and "order" in reason

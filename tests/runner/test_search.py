"""The search without AI (docs/TEST_ENGINE.md section 7), compared with the simulator."""

import importlib.util
import random
import re
from collections import Counter
from pathlib import Path

import pytest
from made_up_case import setups
from practice_shop import creating, disposable, reset_with, states
from settings_api import AUDIT, FAILED, PASSED, SettingsApi, settings_case
from started_case import REGION, StartedCase
from table_api import TableApi, with_headers

from whodiffit.report import not_explored, smaller_sets
from whodiffit.runner.runner import CaseStopped, paths_of
from whodiffit.runner.search import Found, Search, in_priority

ROOT = Path(__file__).parents[2]
NOWHERE = "http://127.0.0.1:9"
P, T, U = "pass", "target failure", "unclear"

spec = importlib.util.spec_from_file_location("sim", ROOT / "docs/simulation/engine_sim.py")
sim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sim)


@pytest.fixture
def many(tmp_path, database):
    """Starts many cases quickly. Only the waiting for the disk is left out, not a rule."""
    database._connection.execute("PRAGMA synchronous = OFF")
    numbers = iter(range(1_000_000))

    def start_case(**options) -> StartedCase:
        folder = tmp_path / str(next(numbers))
        folder.mkdir()
        return StartedCase(folder / "case", database, NOWHERE, **options)

    return start_case


def names_of(units) -> frozenset[str]:
    return frozenset(path.removeprefix("/request/headers/x-") for path in paths_of(units))


def search_of(api: TableApi, order: str | list[str] | None = None) -> Search:
    units = {"".join(names_of([unit])): unit for unit in api.started.runner.units}
    chosen = [units[name] for name in order] if order else list(units.values())
    return Search(api.started.runner, api.started.database, chosen)


def labels_of(api: TableApi) -> dict[frozenset[str], str | None]:
    return {
        names_of(units): api.row(cause)["label"]
        for cause, units in api.started.runner.causes().items()
    }


def final_set(api: TableApi, found: Found) -> str | None:
    if found.cause_id is None:
        return None
    return "".join(sorted(names_of(api.started.runner.causes()[found.cause_id])))


def sets_tested(api: TableApi) -> list[tuple[str, str]]:
    """The kind of each test after the starting checks, and what was changed in it."""
    sets = {
        test["id"]: "".join(sorted(name[-1] for name in paths))
        for paths, tests in api.started.runner.tests_by_set().items()
        for test in tests
    }
    rows = api.started.database.select("tests")
    return [(row["kind"], sets[row["id"]]) for row in rows if row["id"] in sets]


# --- The same faults in the simulator and in the real engine


def compare(many, kind: str, seed: int, size: int = 20, guess: str | None = None, **noise) -> dict:
    """Run both on the same fault, with the same replies in the same order."""

    def engine():
        rng = random.Random(seed)
        fault, blocked, manual, right = sim.fault(kind, size, rng)
        options = noise | ({"drift": rng.randint(17, 60)} if "drift" in noise else {})
        made = sim.Engine(fault, size, rng, blocked, manual, **options)
        others = [unit for unit in made.auto if unit not in (right or ())]
        first = right if guess == "right" else {rng.choice(others)} if guess else None
        return made, fault, first

    expected, fault, first = engine()
    end, final, minimal = expected.run(first)
    replies, _, _ = engine()  # gives the same replies again, one by one

    def name(units):
        return frozenset(f"{unit:02d}" for unit in units)

    started = many(**with_headers(*sorted(name(range(size))), testable=sorted(name(expected.auto))))
    letters = {"P": P, "T": T, "U": U}
    api = TableApi(
        started, lambda bad: letters[replies.read(frozenset(int(number) for number in bad))]
    )
    try:
        started.runner.check_start()
    except CaseStopped:
        assert end == "refused"
        return {"end": end}
    order = [f"{unit:02d}" for unit in expected.auto]
    order += sorted(name(range(size)) - set(order))
    found = search_of(api, order).run(api.cause(*name(first)) if first else None)

    assert (end == "finished") == (found.stopped is None)
    assert len(api.sent) == expected.requests
    causes = started.runner.causes()
    assert (None if found.cause_id is None else names_of(causes[found.cause_id])) == (
        None if final is None else name(final)
    )
    assert found.is_minimal == (final is not None and minimal == "confirmed")
    if found.cause_id is not None:  # the report works it out again, from the saved rows
        left_out = smaller_sets(started.database, started.case_id, api.row(found.cause_id))
        assert (left_out in ("one unit", "rejected")) == found.is_minimal
    ours = labels_of(api)
    theirs = {name(units): label for units, (label, _, _) in expected.labels.items()}
    # If the case stops during a proof, the simulator gives no label and the engine Unconfirmed.
    unfinished = {units: label for units, label in ours.items() if units not in theirs}
    assert ours == theirs | unfinished
    assert list(unfinished.values()) in ([], ["Unconfirmed"] * (found.stopped is not None))

    def is_right(units):
        everything = frozenset(range(size))
        return fault(frozenset(units)) == "T" and fault(everything - units) == "P"

    return {
        "end": end,
        "found": final is not None,
        "is_right": final is not None and is_right(final),
        "all_right": all(is_right(units) for units, _, _ in expected.verified),
        "minimal": found.is_minimal,
    }


@pytest.mark.covers("TE-01", "TE-02", "TE-03", "TE-04", "TE-05")
@pytest.mark.parametrize("kind", [*sim.BASIC, "xor with fixed", "cause fixed"])
def test_the_engine_and_the_simulator_agree(many, kind):
    for seed in range(9_000_000, 9_000_010):
        result = compare(many, kind, seed)
        assert result["end"] == "finished"
        assert result["found"] == result["is_right"] == (kind != "cause fixed")


@pytest.mark.parametrize("guess", ["right", "wrong"])
def test_the_engine_and_the_simulator_agree_after_a_first_guess(many, guess):
    for seed in range(9_000_000, 9_000_010):
        for kind in ("one cause", "combined", "independent"):
            assert compare(many, kind, seed, guess=guess)["is_right"]


@pytest.mark.parametrize("part", range(10))  # each with its own small database
def test_random_faults_never_give_a_wrong_verified_set(many, part):
    """Thousands of tables with a result for every combination of up to seven units."""
    for seed in range(part * 100, (part + 1) * 100):
        size = 3 + seed % 5
        # Every condition in docs/TEST_ENGINE.md section 8 holds: nothing hides the failure.
        assert compare(many, "random, never hides", seed, size)["is_right"]
        result = compare(many, "random, any pattern", seed, size)
        assert result["all_right"] and result["found"] == result["is_right"]


# How 40 cases end for each kind of unstable replies: with a Verified cause, with one although the
# case stopped later, without one, and stopped by the starting check, a drift or the limit.
# None is wrong. If a number changes, the change needs a reason.
UNSTABLE = {
    "5% misleading": ({"noise": "random", "q": 0.05}, (36, 0, 0, 3, 1, 0)),
    "10% misleading": ({"noise": "random", "q": 0.1}, (26, 1, 0, 12, 1, 0)),
    "10% unclear": ({"noise": "unclear", "q": 0.1}, (26, 1, 0, 12, 1, 0)),
    "fails 80% of the time": ({"noise": "intermittent", "q": 0.2}, (11, 0, 0, 17, 9, 3)),
    "fails half the time": ({"noise": "intermittent", "q": 0.5}, (0, 0, 0, 40, 0, 0)),
    "bursts": ({"noise": "bursts", "q": 0.02}, (11, 3, 0, 10, 16, 0)),
    "turns random": ({"drift": 1}, (0, 0, 0, 0, 40, 0)),
}


@pytest.mark.parametrize(("noise", "expected"), UNSTABLE.values(), ids=UNSTABLE)
def test_unstable_replies_end_as_saved_here(many, noise, expected):
    ends = Counter()
    for seed in range(9_000_000, 9_000_040):
        result = compare(many, sim.BASIC[seed % 5], seed, **noise)
        if result.get("found"):
            assert result["is_right"]
            ends["Verified" if result["end"] == "finished" else "Verified, then stopped"] += 1
        else:
            ends[result["end"]] += 1
    kinds = ("Verified", "Verified, then stopped", "finished", "refused", "drift", "limit")
    assert tuple(ends[kind] for kind in kinds) == expected


# --- What the search finds, step by step


@pytest.fixture
def table(many):
    def make(answer, names="abc", **options) -> TableApi:
        return TableApi(many(**with_headers(*names) | options), answer)

    return make


def fails_with(*sets: str):
    """The target failure appears when every unit of one of these sets has its failing value."""
    return lambda bad: T if any(set(names) <= bad for names in sets) else P


@pytest.mark.covers("TE-02")
def test_combined_causes_are_verified_without_a_claim_about_one_of_them(table):
    api = table(fails_with("ab"))
    found = search_of(api).run()
    assert (final_set(api, found), found.is_minimal) == ("ab", True)
    labels = labels_of(api)
    assert labels == {
        frozenset("ab"): "Verified",
        frozenset("a"): "Unconfirmed",
        frozenset("b"): "Unconfirmed",
    }


@pytest.mark.covers("TE-03")
def test_what_causes_the_failure_and_what_repairs_it_are_two_statements(table):
    api = table(fails_with("a", "b"))
    found = search_of(api).run()
    assert (final_set(api, found), found.is_minimal) == ("ab", True)
    reasons = {
        names_of(units): api.row(cause)["label_reason"]
        for cause, units in api.started.runner.causes().items()
    }
    assert reasons[frozenset("a")] == (
        "It breaks the working setup. It does not repair the failing one."
    )
    assert "repaired the failing setup and broke the working one" in reasons[frozenset("ab")]


@pytest.mark.covers("TE-04")
@pytest.mark.parametrize("has_room", [True, False])
def test_a_hidden_cause_after_the_first_six_units_is_found_if_the_limit_allows(table, has_room):
    """Changing everything together never shows it, so only trying each unit finds it."""

    def hidden(bad):
        if table_api.role == "working":
            return T if bad == {"h"} else P
        return P if bad == set("abcdefg") else T

    limit = "" if has_room else "[limits]\nrequests = 120\n\n"
    options = with_headers(*"abcdefgh")
    change = options["change"]
    options["change"] = lambda text: change(text).replace(
        "[targets.working]", f"{limit}[targets.working]", 1
    )
    table_api = table(hidden, "abcdefgh", **options)
    found = search_of(table_api).run()
    if has_room:
        assert (final_set(table_api, found), found.stopped) == ("h", None)
        singles = [name for kind, name in sets_tested(table_api) if kind == "search"]
        assert singles[-2:] == ["h", "h"] and "g" in singles
    else:
        assert found.cause_id is None and "not enough requests left" in found.stopped
        (case,) = table_api.started.database.select("cases")
        assert case["state"] == "stopped"
        assert (
            frozenset({"/request/headers/x-h"})
            in not_explored(table_api.started.database, table_api.started.case_id).single_units
        )


@pytest.mark.covers("TE-05")
def test_a_cause_that_is_in_no_file_is_not_proven(table):
    api = table(lambda bad: P if api.role == "working" else T)
    found = search_of(api).run()
    assert found == Found(None)
    assert set(labels_of(api).values()) <= {"Ruled out", "Unconfirmed"}
    left = not_explored(api.started.database, api.started.case_id)
    assert left.single_units == left.pairs == left.not_testable == []


@pytest.mark.covers("TE-15")
def test_an_unclear_result_without_a_unit_makes_no_claim_that_the_set_is_minimal(table):
    api = table(lambda bad: {"": P, "ab": T}.get("".join(sorted(bad)), U), "ab")
    found = search_of(api).run()
    assert (final_set(api, found), found.is_minimal, found.stopped) == ("ab", False, None)


@pytest.mark.covers("TE-16")
def test_two_units_that_can_each_be_left_out_are_not_left_out_together(table):
    """With `d`, either `a` or `b` is enough. The first guess has all three."""

    def answer(bad):
        if api.role == "working":
            return T if "d" in bad and bad & {"a", "b"} else P
        return P if not bad & {"d"} and len(bad & {"a", "b"}) < 2 else T

    api = table(answer, "abd")
    found = search_of(api).run(api.cause("a", "b", "d"))
    assert (final_set(api, found), found.is_minimal) == ("bd", True)
    proven = list(dict.fromkeys(name for kind, name in sets_tested(api) if kind != "search"))
    assert proven == ["abd", "bd", "d", "b"]  # never `d` before a set with one unit more


def test_a_repair_search_finds_what_the_break_search_cannot(table):
    """The working setup never fails, so only one direction can point to the cause."""
    api = table(lambda bad: T if api.role == "failing" and "b" in bad else P)
    assert search_of(api).run() == Found(None)
    assert labels_of(api)[frozenset("b")] == "Unconfirmed"
    assert api.row(api.cause("b"))["label_reason"].startswith("It repairs the failing setup.")


def test_a_label_is_never_tested_again_in_the_search(table):
    api = table(fails_with("b"))
    wrong = api.cause("a")
    assert api.started.runner.prove(wrong) == "Ruled out"
    before = len(api.sent)
    found = search_of(api).run(wrong)
    assert final_set(api, found) == "b" and len(api.sent) > before
    proofs = [each for each in sets_tested(api) if each[0] != "search"]
    assert proofs.count(("repair", "a")) == proofs.count(("break", "a")) == 1
    searches = [each for each in api.started.database.select("tests") if each["kind"] == "search"]
    assert len({(t["setup_id"], t["change_set_id"]) for t in searches}) == len(searches)


@pytest.mark.parametrize("is_drifting", [False, True])
def test_a_case_that_stops_while_a_set_is_made_smaller_keeps_its_verified_cause(table, is_drifting):
    """The last check of the first smaller set drifts. The other unit is not tried any more."""
    readings = 0

    def answer(bad):
        nonlocal readings
        readings += 1
        # Two rounds of the pair take 36 readings. Then a smaller set: 9 for each of its 2 tests.
        return U if is_drifting and readings > 36 + 15 else fails_with("a", "b")(bad)

    api = table(answer, "ab")
    found = search_of(api).run(api.cause("a", "b"))
    assert final_set(api, found) == "ab"
    assert found.is_minimal != is_drifting
    assert (found.stopped is not None) == is_drifting
    if is_drifting:
        assert "no longer gives its expected result" in found.stopped
        assert labels_of(api) == {frozenset("ab"): "Verified", frozenset("b"): "Unconfirmed"}


# --- What a search test does and does not do


def test_a_search_test_skips_the_unchanged_setup_and_labels_nothing(table):
    api = table(fails_with("a"))
    runner = api.started.runner
    units = [unit for unit in runner.units if names_of([unit]) == {"a"}]
    assert runner.search_test("break", units) == T
    assert api.sent == [("test", T)] * 2
    assert runner.search_test("break", units) == T and len(api.sent) == 2  # only once
    assert runner.search_test("repair", units) == P and len(api.sent) == 4
    (one, two) = api.started.database.select("tests")
    assert (one["kind"], one["cause_id"], one["round"], one["valid"]) == ("search", None, None, 1)
    assert one["change_set_id"] == two["change_set_id"]
    assert api.started.database.select("causes") == []
    assert runner.prove(api.cause("a")) == "Verified"  # a proof uses nothing of the search
    assert len(api.sent) == 4 + 36


def small_limit(options: dict, requests: int) -> dict:
    change = options["change"]
    return options | {
        "change": lambda text: change(text).replace(
            "[targets.working]", f"[limits]\nrequests = {requests}\n\n[targets.working]", 1
        )
    }


@pytest.mark.parametrize(("requests", "starts"), [(107, False), (108, True)])
def test_a_search_test_starts_only_if_a_full_proof_still_fits(many, requests, starts):
    """Two rounds of two tests, with 9 readings each of the test and both unchanged checks."""
    started = many(**small_limit(with_headers(*"abc"), requests))
    api = TableApi(started, fails_with("a"))
    if starts:
        assert started.runner.search_test("break", started.runner.units) == T
    else:
        with pytest.raises(CaseStopped, match="not enough requests left"):
            started.runner.search_test("break", started.runner.units)
        assert api.sent == []


SAME = (0, 2, "longest_effect_seconds = 0\n" + AUDIT)


class Person:
    """Does what is asked, except for the settings in `refuses`."""

    def __init__(self, api: SettingsApi, refuses: str = ""):
        self.api, self.refuses = api, refuses
        self.approved: list[str] = []  # the approval of each test with a manual change

    def __call__(self, question: str) -> bool:
        if "Please do this now" in question:
            role = "cust-1001" if "in the working setup" in question else "cust-1002"
            name = question.split("the permission ")[1][0]
            self.api.values[role][name] = 1 - self.api.values[role][name]
            return True
        if "May whodiffit run this test" not in question:
            return True
        named = [name for name in "abmnopqrs" if f"check /settings/{name}" in question]
        self.approved.append("".join(named))
        return not set(named) & set(self.refuses)


def settings_search(start, api, names, manual, person, order=None, **options):
    case = settings_case(names, times=dict.fromkeys(names, SAME), manual=manual)
    started = start(api.address, sleep=lambda _: None, **case | options)
    started.changes._ask = person
    started.approvals._ask = person
    units = {unit.differences[0].path[-1]: unit for unit in started.runner.units}
    return started, Search(started.runner, started.database, [units[n] for n in order or names])


def paths(*names: str) -> list[frozenset[str]]:
    return [frozenset(f"/settings/{name}" for name in each) for each in names]


@pytest.mark.parametrize("needed", [any, all])
def test_a_manual_unit_is_tried_with_what_worked_in_one_direction(start, needed):
    """The program can change only one of them. It repairs the failure, or only causes it."""
    with SettingsApi("am") as api:
        api.tested = lambda values: PASSED if needed(values.values()) else FAILED
        person = Person(api)
        started, search = settings_search(start, api, "am", "m", person)
        found = search.run()
        units = started.runner.causes()[found.cause_id]
        assert paths_of(units) == {"/settings/a", "/settings/m"}
        assert found.is_minimal and found.stopped is None
        assert api.values == {"cust-1001": {"a": 1, "m": 1}, "cust-1002": {"a": 0, "m": 0}}
    assert set(states(started)) == {"restored"}


def test_a_declined_manual_set_is_listed_and_not_asked_again(start):
    with SettingsApi("am") as api:
        api.tested = lambda values: PASSED if values["m"] else FAILED
        person = Person(api, refuses="m")
        started, search = settings_search(start, api, "am", "m", person)
        assert search.run() == Found(None)
        asked = [each for each in person.approved if "m" in each]
        assert asked == ["m"]
        left = not_explored(started.database, started.case_id)
    assert left.declined == paths("m")
    assert left.manual_sets == left.single_units == []
    assert left.pairs == paths("am")  # `a` did nothing alone, so `m` was not tried with it


def test_at_most_six_sets_with_manual_units_are_tried(start):
    names = "mnopqrs"
    with SettingsApi(names) as api:
        api.tested = lambda values: PASSED
        person = Person(api, refuses=names)
        started, search = settings_search(start, api, names, names, person)
        assert search.run() == Found(None)
        assert person.approved == list("mnopqr")
        left = not_explored(started.database, started.case_id)
    assert left.declined == paths(*"mnopqr")
    assert left.manual_sets == paths("s")
    assert len(left.pairs) == 21


def test_a_manual_set_from_an_earlier_step_counts_as_one_of_the_six(start):
    """The program can break with `m`, so the break search finds it. The user repairs with it."""
    names = "amnopqrs"
    times = dict.fromkeys(names, SAME)
    by_user = settings_case(names, times=times, manual=names[1:])
    by_program = settings_case(names, times=times, manual=names[2:])
    options = mixed(by_program, by_user, lambda part: 'setup = "working"' in part)
    with SettingsApi(names) as api:
        api.tested = lambda values: (
            PASSED if values is api.values["cust-1001"] and values["m"] else FAILED
        )
        person = Person(api, refuses=names[2:])
        started, search = settings_search(
            start, api, names, names, person, change=options["change"]
        )
        assert search.run() == Found(None)
        # The search also changed `a` and `m` together. That was not a test of a manual set.
        assert "am" in person.approved
        alone = [each for each in person.approved if each in names[1:]]
        assert list(dict.fromkeys(alone)) == list("mnopqr")
        assert not_explored(started.database, started.case_id).manual_sets == paths("s")


def test_each_manual_unit_is_tried_alone_and_with_every_automatic_set_that_worked_one_way(start):
    """`c` can be changed in the failing setup only, so no set with it could be Verified."""
    case = settings_case("abcm", times=dict.fromkeys("abcm", SAME), manual="m")
    nothing = case | {"change": lambda text: "\n[[changes]]\n" * 8}
    options = mixed(
        case, nothing, lambda part: not ('"/settings/c"' in part and 'setup = "working"' in part)
    )
    with SettingsApi("abcm") as api:
        api.tested = lambda values: PASSED if any(values.values()) else FAILED
        started, search = settings_search(
            start, api, "abcm", "m", Person(api), change=options["change"]
        )
        for unit in started.runner.units[:3]:
            assert started.runner.prove(started.runner.add_cause([unit], "agent")) == "Unconfirmed"
        assert [paths_of(units) for units in search._manual_sets()] == paths("m", "am", "bm")
        assert search._manual_sets_tested() == 0
        left = not_explored(started.database, started.case_id)
    assert (left.manual_sets, left.pairs) == (paths("m", "am", "bm"), paths("ab"))


def test_growing_uses_what_the_program_can_change_in_that_direction(start):
    """`a` breaks alone. With it, `m` or `b` repairs, and `m` comes first in the order."""
    times = dict.fromkeys("amb", SAME)
    by_user = settings_case("amb", times=times, manual="m")
    by_program = settings_case("amb", times=times)
    options = mixed(by_user, by_program, lambda part: 'setup = "working"' in part)

    def tested(values):
        is_working = values is api.values["cust-1001"]
        return PASSED if values["a"] and (is_working or values["m"] or values["b"]) else FAILED

    with SettingsApi("amb") as api:
        api.tested = tested
        started, search = settings_search(
            start, api, "amb", "m", Person(api), change=options["change"]
        )
        found = search.run()
        units = started.runner.causes()[found.cause_id]
        assert paths_of(units) == {"/settings/a", "/settings/m"}


def test_a_smaller_set_that_was_declined_makes_no_claim_that_the_set_is_minimal(start):
    with SettingsApi("mn") as api:
        api.tested = lambda values: PASSED if any(values.values()) else FAILED
        person = Person(api)
        started, search = settings_search(start, api, "mn", "mn", person)
        units = started.runner.units
        assert started.runner.prove(started.runner.add_cause(units, "agent")) == "Verified"
        person.refuses = "mn"
        found = search.make_smaller(units)
        assert paths_of(started.runner.causes()[found.cause_id]) == {"/settings/m", "/settings/n"}
        assert (found.is_minimal, found.stopped) == (False, None)


def test_a_set_whose_test_did_not_finish_is_listed_as_not_reached(start):
    """The API accepts each change of `a` and then ignores it."""
    with SettingsApi("ab") as api:
        write = api.write
        api.write = lambda values, name, value: name == "a" or write(values, name, value)
        started, search = settings_search(start, api, "ab", "", Person(api))
        assert search.run() == Found(None)
        left = not_explored(started.database, started.case_id)
    assert (left.single_units, left.pairs) == (paths("a"), paths("ab"))


def test_settings_on_the_server_are_changed_and_put_back_in_a_search(start):
    with SettingsApi("ab") as api:
        api.tested = lambda values: PASSED if values["b"] else FAILED
        started, search = settings_search(start, api, "ab", "", Person(api))
        found = search.run()
        assert paths_of(started.runner.causes()[found.cause_id]) == {"/settings/b"}
        assert api.values == {"cust-1001": {"a": 1, "b": 1}, "cust-1002": {"a": 0, "b": 0}}
    assert set(states(started)) == {"restored"}


def mixed(first: dict, second: dict, is_first) -> dict:
    """A case with the changes of `first` where `is_first(part)`, and else those of `second`."""

    def change(text):
        line = "\n[[changes]]\n"
        parts = [case["change"](text).split(line) for case in (first, second)]
        chosen = [one if is_first(one) else two for one, two in zip(*parts, strict=True)]
        return line.join(part for part in chosen if part)

    return first | {"change": change}


def test_what_can_be_changed_in_one_setup_only_is_used_there_and_listed(start):
    """`b` can be changed in the working setup only, so its cause cannot be Verified."""
    case = settings_case("abc", times=dict.fromkeys("abc", SAME))
    nothing = case | {"change": lambda text: "\n[[changes]]\n" * 6}
    options = mixed(
        case, nothing, lambda part: not ('"/settings/b"' in part and 'setup = "failing"' in part)
    )
    with SettingsApi("abc") as api:
        api.tested = lambda values: PASSED if values["b"] else FAILED
        started, search = settings_search(
            start, api, "abc", "", Person(api), change=options["change"]
        )
        assert search.run() == Found(None)
        (cause,) = [
            started.database.select("causes", id=number)[0]
            for number, units in started.runner.causes().items()
            if paths_of(units) == {"/settings/b"}
        ]
        assert cause["label"] == "Unconfirmed"
        assert "break test gave a target failure" in cause["label_reason"]
        # Nothing was tried that this case cannot do.
        assert {test["state"] for test in started.database.select("tests")} == {"finished"}
        left = not_explored(started.database, started.case_id)
    assert left.not_testable == paths("b")
    assert left.single_units == left.pairs == []


def test_a_unit_that_could_never_be_proven_does_not_hide_a_set_that_can(start):
    """`n` can be changed in the working setup only. With `a` alone, it is enough for a failure."""
    case = settings_case("abcdn", times=dict.fromkeys("abcdn", SAME))
    nothing = case | {"change": lambda text: "\n[[changes]]\n" * 10}
    options = mixed(
        case, nothing, lambda part: not ('"/settings/n"' in part and 'setup = "failing"' in part)
    )

    def tested(values):
        bad = {name for name, value in values.items() if not value}
        return FAILED if {"a", "n"} <= bad or set("abcd") <= bad else PASSED

    with SettingsApi("abcdn") as api:
        api.tested = tested
        started, search = settings_search(
            start, api, "abcdn", "", Person(api), order="nabcd", change=options["change"]
        )
        found = search.run()
        assert found.cause_id is not None
        units = started.runner.causes()[found.cause_id]
        assert paths_of(units) == {f"/settings/{name}" for name in "abcd"}


def test_a_unit_that_is_manual_in_one_setup_only_is_a_manual_unit(start):
    """The program can repair with `m`, and the user breaks with it. Only `m` alone is needed."""
    times = dict.fromkeys("abm", SAME)
    by_user = settings_case("abm", times=times, manual="m")
    by_program = settings_case("abm", times=times)
    options = mixed(by_user, by_program, lambda part: 'setup = "working"' in part)

    def tested(values):
        # In the failing setup, `a` and `b` hide what `m` does, so the repair search finds nothing.
        is_hidden = values is api.values["cust-1002"] and (values["a"] or values["b"])
        return PASSED if values["m"] and not is_hidden else FAILED

    with SettingsApi("abm") as api:
        api.tested = tested
        person = Person(api)
        started, search = settings_search(start, api, "abm", "m", person, change=options["change"])
        found = search.run()
        assert paths_of(started.runner.causes()[found.cause_id]) == {"/settings/m"}
    assert person.approved.count("m") > 0


def test_manual_units_come_before_small_sets_and_only_join_automatic_sets(start):
    """Nothing is found, so every step runs. `m` alone repairs, but it is not an automatic set."""
    with SettingsApi("abmn") as api:
        person = Person(api)
        started, search = settings_search(start, api, "abmn", "mn", person)
        api.tested = lambda values: PASSED if values["m"] or values["n"] else FAILED
        suspected = started.runner.add_cause([search._manual[0]], "agent")
        assert search.run(suspected) == Found(None)
        assert set(person.approved) >= {"m", "n"} and "mn" not in person.approved
        tests = {
            "".join(sorted(path[-1] for path in each)): [row["id"] for row in rows]
            for each, rows in started.runner.tests_by_set().items()
        }
    assert max(tests["n"]) < min(tests["a"])


@pytest.mark.parametrize(
    ("kind", "units", "most"),
    [
        ("request", 3, 2 * 2 * 27),
        ("server", 1, 2 * (2 * 27 + 5 * 2)),
        ("server", 3, 2 * (2 * 27 + 5 * 4)),  # an estimate for two units, however many there are
        ("item", 1, 2 * (2 * 27 * 4 + 5 * 2)),
        ("reset", 1, 2 * (2 * 27 * 2 + 5 * 2)),
    ],
)
def test_the_estimate_of_a_full_proof(many, kind, units, most):
    options = {
        "request": with_headers(*"abc"),
        "server": settings_case("abc", times=dict.fromkeys("abc", SAME)),
        "item": creating(),
        "reset": disposable(reset_with()),
    }
    runner = many(**options[kind]).runner
    chosen = runner.units[:units]
    if kind in ("item", "reset"):
        chosen = [unit for unit in runner.units if paths_of([unit]) == {REGION}]
    runner._run = lambda test, steps: None  # nothing is sent
    runner._limits.requests_left = lambda: most
    assert runner.search_test("repair", chosen) is None
    runner._limits.requests_left = lambda: most - 1
    with pytest.raises(CaseStopped, match="to prove what the search could find"):
        runner.search_test("break", chosen)


@pytest.mark.parametrize(
    ("options", "usual", "held"),
    [
        # Each undo holds back 1 + 20 + 3 requests. The estimate has 2 for each, and 9 readings
        # after them. An item holds back one more, and each reading with an item takes 4 requests.
        (settings_case("ab", times=dict.fromkeys("ab", (0, 5, AUDIT))), 108 + 40, 2 * 22 - 9),
        (creating(), 4 * 108 + 20, 22 + 23 - 4 * 9),
    ],
    ids=["settings", "item"],
)
def test_the_estimate_leaves_room_for_the_undo_reserve(many, options, usual, held):
    """What must be held back in the last test of a proof can be more than undoing really takes."""

    def change(text: str) -> str:
        return re.sub("most_checks = [12]", "most_checks = 20", options["change"](text))

    runner = many(**options | {"change": change}).runner
    units = [
        unit for unit in runner.units if paths_of([unit]) & {"/settings/a", "/settings/b", REGION}
    ]
    assert runner._proof_cost(units) == usual + held


# --- The order


def test_a_path_that_ends_with_a_number_can_be_named_in_the_logs(many):
    pair = setups()
    for setup, value in zip(pair, ("good", "bad"), strict=True):
        setup["settings"], setup["permissions"] = {}, []
        setup["request"] |= {"headers": {}, "query": dict.fromkeys(("10", "20", "30"), value)}
    edit = with_headers("10", "20", "30")["change"]
    started = many(
        working=pair[0],
        failing=pair[1],
        change=lambda text: edit(text).replace("/headers/x-", "/query/"),
    )
    logs = started.case.folder / "logs"
    logs.mkdir()
    (logs / "app.log").write_text("12:10:20 bad value at /request/query/30")
    ordered = in_priority(started.case, started.runner.units)
    # The bare numbers are only a time of day, so they name nothing.
    assert [paths_of([unit]).pop()[-2:] for unit in ordered] == ["30", "10", "20"]


def test_units_named_in_the_failing_reply_or_the_logs_come_first(many, tmp_path):
    options = with_headers("alpha", "beta", "gamma", "delta-two", "delta")
    options["failing"]["response"]["body"] = {"code": "permission_missing", "field": "X-Gamma"}
    started = many(**options)
    logs = started.case.folder / "logs"
    logs.mkdir()
    (logs / "app.log").write_text("ERROR x-delta-two was refused; prefix-x-beta is something else")
    (started.case.folder / "docs").mkdir()
    (started.case.folder / "docs/api.md").write_text("x-alpha is described here")
    ordered = in_priority(started.case, started.runner.units)
    names = ["".join(names_of([unit])) for unit in ordered]
    assert names == ["delta-two", "gamma", "alpha", "beta", "delta"]

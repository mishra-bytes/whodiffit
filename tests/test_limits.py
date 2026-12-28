"""The four limits. A clock that the test controls replaces the real one."""

import ast
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from whodiffit.db import open_database
from whodiffit.limits import CLOCK, LimitReached, Limits, LimitValues

RESERVE_AND_WAIT = """
import sys
from whodiffit.db import open_database
from whodiffit.limits import Limits, LimitValues
with open_database() as database:
    case = database.insert("cases", state="running", started_at=1.0)
    limits = Limits(database, case, LimitValues())
    limits.hold_for_undo(2, 10)
    limits.reserve_request(5, purpose="test")
    limits.reserve_request(5, purpose="undo", limit="reserve")
    limits.reserve_ai_call(300_000, 180)
    print("reserved", flush=True)
    sys.stdin.read()
"""


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make(database, clock):
    def make_limits(**values) -> Limits:
        case = database.insert("cases", state="running", started_at=1.0)
        return Limits(database, case, LimitValues(**values), clock)

    return make_limits


def send(limits, **options):
    purpose = "undo" if options.get("limit") else "test"
    return limits.reserve_request(options.pop("timeout", 1), purpose=purpose, **options)


def test_the_defaults_are_the_approved_ones():
    assert LimitValues() == LimitValues(600, 3600, 25, 2_000_000)


def test_each_request_is_saved_before_it_is_sent_until_the_limit(database, make):
    limits = make(requests=3)
    rows = [send(limits) for _ in range(3)]
    with pytest.raises(LimitReached, match="request limit"):
        send(limits)
    saved = database.select("requests")
    assert [row["id"] for row in saved] == rows
    assert [row["sequence"] for row in saved] == [1, 2, 3]


def test_a_request_that_might_not_end_in_time_is_refused(database, make, clock):
    limits = make(seconds=60)
    clock.now += 50
    send(limits, timeout=10)
    with pytest.raises(LimitReached, match="time limit"):
        send(limits, timeout=10.5)
    assert len(database.select("requests")) == 1


def test_ordinary_requests_cannot_use_what_is_held_for_undoing(database, make):
    limits = make(requests=5)
    limits.hold_for_undo(requests=2, seconds=20)
    for _ in range(3):
        send(limits)
    with pytest.raises(LimitReached):
        send(limits)
    for _ in range(2):
        send(limits, limit="reserve")
    with pytest.raises(LimitReached, match="used up"):
        send(limits, limit="reserve")
    used = [row["limit_used"] for row in database.select("requests")]
    assert used == ["normal"] * 3 + ["reserve"] * 2


def test_ordinary_work_cannot_use_the_time_held_for_undoing(make, clock):
    limits = make(seconds=100)
    limits.hold_for_undo(requests=1, seconds=30)
    limits.check_time(70)
    with pytest.raises(LimitReached):
        limits.check_time(71)
    clock.now += 75
    with pytest.raises(LimitReached):
        send(limits, timeout=1)
    send(limits, timeout=25, limit="reserve")


def test_undoing_also_stops_at_the_total_time(make, clock):
    limits = make(seconds=100)
    limits.hold_for_undo(requests=1, seconds=30)
    clock.now += 95
    with pytest.raises(LimitReached):
        send(limits, timeout=6, limit="reserve")


def test_a_reserve_that_does_not_fit_is_refused_and_holds_nothing(make):
    limits = make(requests=5, seconds=100)
    for requests, seconds in ((6, 1), (1, 101)):
        with pytest.raises(LimitReached, match="to undo"):
            limits.hold_for_undo(requests, seconds)
    assert (limits.requests_left(), limits.seconds_left()) == (5, 100)
    limits.hold_for_undo(5, 100)
    with pytest.raises(LimitReached):
        limits.hold_for_undo(1, 0)
    limits.release_undo()
    assert (limits.requests_left(), limits.seconds_left()) == (5, 100)


def test_ai_calls_are_counted_at_their_highest_cost(database, make):
    limits = make(ai_calls=2, ai_cost=1_000_000)
    first = limits.reserve_ai_call(700_000, 180)
    with pytest.raises(LimitReached, match="spending limit"):
        limits.reserve_ai_call(300_001, 180)
    database.update("steps", first, cost=100_000)  # the real cost
    limits.reserve_ai_call(900_000, 180)
    database.update("steps", first, cost=0)
    with pytest.raises(LimitReached, match="agent steps"):
        limits.reserve_ai_call(1, 180)


def test_an_ai_call_that_might_not_end_in_time_is_refused(database, make):
    limits = make(seconds=179)
    with pytest.raises(LimitReached, match="time limit"):
        limits.reserve_ai_call(1, 180)
    assert database.select("steps") == []


def test_other_steps_do_not_use_the_agent_step_limit(database, make):
    limits = make(ai_calls=1)
    database.insert("steps", case_id=1, number=1, kind="start")
    row = limits.reserve_ai_call(1, 1)
    assert database.select("steps", id=row)[0]["number"] == 2


def test_each_case_has_its_own_limits(make):
    first, second = make(requests=1), make(requests=1)
    send(first)
    send(second)
    with pytest.raises(LimitReached):
        send(first)


def test_a_crash_gives_nothing_back():
    process = subprocess.Popen(
        [sys.executable, "-c", RESERVE_AND_WAIT],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout.readline() == "reserved\n"
        process.send_signal(signal.SIGKILL)
        process.wait()
    finally:
        process.kill()
        process.communicate()
    with open_database() as database:
        (case,) = database.select("cases")
        assert database.used(case["id"]) == (2, 1, 300_000)
        assert Limits(database, case["id"], LimitValues()).requests_left() == 598


def test_nothing_is_changed_once_the_reserve_no_longer_fits(make, clock):
    limits = make(seconds=100)
    limits.hold_for_undo(requests=1, seconds=30)
    limits.check_undo_is_held()
    clock.now += 71
    with pytest.raises(LimitReached, match="not enough left"):
        limits.check_undo_is_held()


# --- Time while the computer sleeps


def test_time_while_the_computer_sleeps_counts(database, computer_sleeps):
    """`time.monotonic()` stands still during sleep, so it cannot be the clock of a limit."""
    case = database.insert("cases", state="running", started_at=1.0)
    limits = Limits(database, case, LimitValues(seconds=3600))
    limits.hold_for_undo(1, 10)
    before = time.monotonic()
    computer_sleeps(3601)
    assert time.monotonic() - before < 60
    for limit in ("normal", "reserve"):
        with pytest.raises(LimitReached):
            limits.reserve_request(1, purpose="test", limit=limit)
    with pytest.raises(LimitReached):
        limits.reserve_ai_call(1, 1)


def test_the_clock_is_one_that_goes_on_during_sleep():
    names = {"darwin": "CLOCK_MONOTONIC_RAW", "linux": "CLOCK_BOOTTIME"}
    assert CLOCK == getattr(time, names[sys.platform])
    if sys.platform == "darwin":  # this one stands still, and shows how long the computer slept
        awake = time.clock_gettime(time.CLOCK_UPTIME_RAW)
        assert time.clock_gettime(CLOCK) >= awake - 0.001


def test_no_part_of_the_program_measures_time_with_a_clock_that_stops():
    stops = {"monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns"}
    for file in (Path(__file__).parents[1] / "whodiffit").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            named = getattr(node, "attr", None) or getattr(node, "name", None)
            assert named not in stops, f"{file.name} uses {named}. Use limits.elapsed."


@pytest.mark.covers("Rule 12")
@pytest.mark.parametrize("limit", ["normal", "reserve"])
def test_a_request_is_not_sent_if_saving_it_took_too_long(database, make, clock, limit):
    """A slow disk must not let an ordinary request run into the time for undoing."""
    limits = make(requests=10, seconds=100)
    limits.hold_for_undo(2, 20)
    clock.now += 78 if limit == "normal" else 98
    insert = database.insert

    def slow(*args, **values):
        clock.now += 2
        return insert(*args, **values)

    database.insert = slow
    with pytest.raises(LimitReached):
        limits.reserve_request(1, limit=limit, purpose="test", sent_at=1.0)
    assert database.used(1)[0] == 1  # it stays counted

"""Changes that time out, fail or take effect late: nobody knows whether they happened."""

import time

import pytest
from practice_shop import (
    LATE,
    SHORT,
    change_region,
    practice_shop,
    region_of,
    settled_by,
    states,
)
from started_case import with_change

from whodiffit.runner.guard import Blocked


def assert_blocked(started, start, address, **options):
    """In the same case, and in a new one."""
    with pytest.raises(Blocked):
        started.send("failing")
    with pytest.raises(Blocked):
        change_region(started)
    with pytest.raises(Blocked, match="whodiffit restore 1"):
        start(address, **options)


@pytest.mark.covers("Rule 4")
@pytest.mark.parametrize(("does", "really"), [("lost reply", "eu"), ("never", "us")])
def test_a_timeout_is_unknown_whether_or_not_it_happened(tmp_path, start, does, really):
    with practice_shop(tmp_path, (does, LATE)) as api:
        started = start(api.address, change=with_change(timeout_seconds=SHORT))
        assert not change_region(started)
        assert region_of(api) == really
        assert states(started) == ["unknown"]
        assert not started.changes.undo_all()  # it could still happen, so it is not touched
        assert states(started) == ["unknown"]
        writes = [r for r in api.requests() if r["method"] == "PUT"]
        assert len(writes) == 1
        assert_blocked(started, start, api.address)


@pytest.mark.covers("Rule 4")
@pytest.mark.parametrize("does", ["refused", "error but done"])
def test_an_error_does_not_prove_that_nothing_happened(tmp_path, start, does):
    with practice_shop(tmp_path, (does, 0)) as api:
        started = start(api.address)
        assert not change_region(started)
        assert states(started) == ["unknown"]
        assert not started.changes.undo_all()
        assert_blocked(started, start, api.address)


@pytest.mark.covers("SE-42")
@pytest.mark.parametrize("step", ["apply", "undo"])
def test_a_normal_value_does_not_unblock_before_a_late_change(tmp_path, start, step):
    """The request times out, the value looks normal, and then it takes effect."""
    writes = [("late", LATE)] if step == "apply" else [("normal", 0), ("late", LATE)]
    with practice_shop(tmp_path, *writes) as api:
        started = start(api.address, change=with_change(timeout_seconds=SHORT))
        before = change_region(started)
        assert before == (step == "undo")
        assert not started.changes.undo_all()
        expected = "us" if step == "apply" else "eu"
        assert region_of(api) == expected
        assert states(started) == ["unknown"]
        time.sleep(LATE)
        assert region_of(api) != expected  # now it took effect
        assert states(started) == ["unknown"]
        assert_blocked(started, start, api.address)


@pytest.mark.parametrize("does", ["late", "lost reply", "never", "refused", "error but done"])
def test_the_documented_longest_time_settles_a_change(tmp_path, start, does):
    settling = with_change(timeout_seconds=SHORT, longest_effect_seconds=LATE)
    with practice_shop(tmp_path, (does, LATE)) as api:
        started = start(api.address, change=settling)
        assert not change_region(started)
        assert started.changes.undo_all()
        assert region_of(api) == "us"
        time.sleep(LATE)
        assert region_of(api) == "us"
    assert states(started) == ["restored"]
    # If it was undone, the undo was confirmed at once and nothing about it had to be settled.
    assert settled_by(started) == (["time"] if does in ("never", "refused") else [])


def test_seeing_the_effect_settles_a_change_only_if_the_case_says_so(tmp_path, start):
    settling = with_change(timeout_seconds=SHORT, finished_when_seen=True)
    with practice_shop(tmp_path, ("lost reply", LATE)) as api:
        started = start(api.address, change=settling)
        assert not change_region(started)
        assert started.changes.undo_all()
        assert region_of(api) == "us"
    purposes = [row["purpose"] for row in started.rows()]
    assert purposes.count("undo") == 1


def test_an_undo_that_fails_is_not_sent_again(tmp_path, start):
    settling = with_change(longest_effect_seconds=0)
    with practice_shop(tmp_path, ("normal", 0), ("refused", 0)) as api:
        started = start(api.address, change=settling)
        assert change_region(started)
        assert not started.changes.undo_all()
        assert states(started) == ["not_restored"]
        assert len([r for r in api.requests() if r["method"] == "PUT"]) == 2
        assert_blocked(started, start, api.address)


def test_a_slow_change_is_waited_for(tmp_path, start):
    waiting = with_change(wait_seconds=0.2, most_checks=5)
    with practice_shop(tmp_path, ("slow", 0.4), ("slow", 0.4)) as api:
        started = start(api.address, change=waiting)
        assert change_region(started)
        assert started.changes.undo_all()
        assert region_of(api) == "us"

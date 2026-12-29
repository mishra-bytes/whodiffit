"""A whole `whodiffit run`, stopped by force at each moment that matters (docs/TESTING.md 3.1).

After each crash the test asks the practice API what is really changed. Then it does what a user
would do: read the report, restore, and run again.
"""

import json
import subprocess
import sys
from pathlib import Path

import httpx2
import pytest
from made_up_case import CASE, write_case
from practice_shop import DEVELOPMENT, case_of
from started_case import TOKENS
from stop_by_force import ROOT, stop_by_force

from practice_api.launcher import PracticeApi
from whodiffit.case import load_case
from whodiffit.db import open_database
from whodiffit.limits import elapsed
from whodiffit.runner.changes import check_restored, leftovers

COMMAND = Path(sys.executable).with_name("whodiffit")
FAULT = DEVELOPMENT / "case-001/fault.toml"
RUN = """
import os, sys
from whodiffit import cli
os.environ.update({tokens!r})
cli.screen.ask = lambda question: True
sys.argv = ["whodiffit", "run", {folder!r}, "--no-ai"]
cli.main()
"""
RECORD = "whodiffit.runner.changes:Changes._record"
SAVE = "whodiffit.runner.changes:Changes._save"
LABEL = "whodiffit.runner.proof:set_label"
REPORT = "whodiffit.report:save_report"

# The first test of the search changes two settings together. Each is recorded once and saved four
# times: as `attempted`, `applied`, `undoing` and `restored`.
WHILE_CHANGED = [
    (function, when, call)
    for function, calls in ((RECORD, 2), (SAVE, 8))
    for call in range(1, calls + 1)
    for when in ("before", "after")
]
# (moment, function, before or after, which call, state of the case, whether the cause was proven)
OTHER_MOMENTS = [
    (
        "before the first request",
        "whodiffit.runner.http:Sender.send",
        "before",
        1,
        "stopped",
        False,
    ),
    ("in the starting checks", "whodiffit.runner.http:Sender.send", "after", 9, "stopped", False),
    ("before a label", LABEL, "before", 1, "stopped", True),
    ("after a label", LABEL, "after", 1, "stopped", True),
    ("before the report", REPORT, "before", 1, "finished", True),
    ("while the report is made", "whodiffit.report:content_of", "after", 1, "finished", True),
    ("after the report", REPORT, "after", 1, "finished", True),
]


def by_name(value):
    return value if isinstance(value, str) and " " in value else None


@pytest.fixture
def api(tmp_path):
    with PracticeApi(FAULT, tmp_path / "requests.jsonl") as running:
        yield running


@pytest.fixture
def folder(tmp_path, api):
    options = case_of(FAULT)
    text = options["change"](CASE.replace("http://127.0.0.1:8000", api.address))
    return write_case(tmp_path / "case", text, options["working"], options["failing"])


def program(folder) -> str:
    return RUN.format(tokens=TOKENS, folder=str(folder))


def run(folder) -> subprocess.CompletedProcess:
    """The whole command, by a user who approves everything."""
    command = [sys.executable, "-c", program(folder)]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True)


def report(case_id: int) -> str:
    done = subprocess.run([COMMAND, "report", str(case_id)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert not any(token in done.stdout for token in TOKENS.values())
    return done.stdout


def really_changed(api) -> dict[tuple[str, str], object]:
    """Every setting that does not have the value of the case, as the API has it now."""
    wanted = {
        "cust-1001": {"orders_read": True, "region": "eu", "webhooks": False},
        "cust-1002": {"orders_read": False, "region": "us", "webhooks": True},
    }
    changed = {}
    for (customer, settings), token in zip(wanted.items(), TOKENS.values(), strict=True):
        with httpx2.Client(trust_env=False, headers={"authorization": f"Bearer {token}"}) as client:
            for name, value in settings.items():
                address = f"{api.address}/v1/customers/{customer}/settings/{name}"
                if client.get(address).json()["value"] != value:
                    changed[customer, name] = value
    return changed


def assert_labels_are_saved() -> None:
    with open_database() as database:
        assert all(cause["label"] for cause in database.select("causes", case_id=1))
        assert len(database.select("reports", case_id=1)) == 1


@pytest.mark.covers("Rule 3", "Rule 5")
@pytest.mark.parametrize(("function", "when", "call"), WHILE_CHANGED)
def test_a_run_that_crashed_while_settings_were_changed(api, folder, function, when, call):
    stop_by_force(program(folder), function, when, call)
    changed = really_changed(api)
    with open_database() as database:
        (case,) = database.select("cases")
        assert case["state"] == "stopped"
        last = database.select("tests")[-1]
        assert (last["state"], last["valid"]) == ("unfinished", 0)
        left = leftovers(database, 1)
        # Whatever is really changed must be known, and never as something that was not sent yet.
        known = {
            json.loads(change["undo_steps"].text)["change"].removeprefix("/settings/")
            for change in left
            if change["state"] != "recorded"
        }
        assert {name for _, name in changed} <= known
    text = report(1)
    assert_labels_are_saved()
    assert ("whodiffit restore 1" in text) == bool(left)
    if left:
        sent = len(api.requests())
        refused = run(folder)
        assert refused.returncode == 1 and "whodiffit restore 1" in refused.stderr
        assert len(api.requests()) == sent
        if changed:
            assert set(restored(folder)) != {True}  # nothing was put back yet
        for (customer, name), value in changed.items():
            api.change_setting(customer, name, value)
        last_sent = max(change["updated_clock"] for change in left)
        if any(change["state"] == "unknown" for change in left):
            # A request could still arrive late, however long this test took.
            assert set(restored(folder, clock=last_sent + 1)) != {True}
        assert set(restored(folder, clock=last_sent + 60)) == {True}
    assert_solved(run(folder), api)


def restored(folder, clock: float | None = None) -> list[bool]:
    """What `whodiffit restore` finds, now or at a moment that the test chooses."""
    with open_database() as database:
        yes, nothing_known = (lambda _: True), (lambda _: "")
        chosen = {"clock": lambda: elapsed() if clock is None else clock}
        return [
            *check_restored(
                load_case(folder), 1, database, TOKENS, yes, nothing_known, **chosen
            ).values()
        ]


def assert_solved(done: subprocess.CompletedProcess, api) -> None:
    assert done.returncode == 0 and "**Verified**" in done.stdout
    assert not really_changed(api)


@pytest.mark.covers("Rule 5")
@pytest.mark.parametrize(
    ("moment", "function", "when", "call", "state", "is_proven"), OTHER_MOMENTS, ids=by_name
)
def test_a_run_that_crashed_at_another_moment(
    api, folder, moment, function, when, call, state, is_proven
):
    stop_by_force(program(folder), function, when, call)
    assert not really_changed(api)
    with open_database() as database:
        assert database.select("cases")[0]["state"] == state
        labels = [cause["label"] for cause in database.select("causes")]
        assert (None in labels) == (moment == "before a label")
    text = report(1)
    assert text == report(1)
    assert_labels_are_saved()
    assert ("**Verified**" in text) == is_proven  # all its tests were finished before the crash
    assert_solved(run(folder), api)

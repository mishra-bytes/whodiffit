"""Only the scoring program approves by itself, and only for its own practice API."""

import json
import shutil
import socket
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from threading import Thread

import pytest
from practice_runs import case_named, quick

from evaluation import practice_cases
from evaluation.approval import ScoringApproval, ScoringFailed
from evaluation.one_run import own_database, prepared, run_once
from practice_api.launcher import PracticeApi
from whodiffit.case import load_case
from whodiffit.investigation import investigate
from whodiffit.runner.guard import Refused


class OtherProgram:
    """It takes the address of a practice API that has stopped, and counts who comes."""

    def __init__(self, address: str):
        self.visits = 0
        port = int(address.rpartition(":")[2])
        self._listener = socket.create_server(("127.0.0.1", port))
        Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                connection, _ = self._listener.accept()
            except OSError:
                return
            self.visits += 1
            connection.close()

    def close(self) -> None:
        self._listener.close()


def replaced(api: PracticeApi) -> OtherProgram:
    api.process.kill()
    api.process.wait()
    return OtherProgram(api.address)


def changed_case(folder, practice, *pairs: tuple[str, str]):
    """The same practice case, but its `case.toml` says something else."""
    shutil.copytree(practice.folder, folder)
    rules = folder / "case.toml"
    text = rules.read_text("utf-8")
    for old, new in pairs:
        assert old in text
        text = text.replace(old, new, 1)
    rules.write_text(text, "utf-8")
    return replace(practice, folder=folder)


def test_a_failure_that_the_fault_file_cannot_describe_is_refused(tmp_path, monkeypatch):
    """Otherwise a cause that was really proven could be scored as false."""
    for part in ("practice_api/cases/development/case-001", "evaluation/answers/development"):
        shutil.copytree(practice_cases.ROOT / part, tmp_path / part)
    monkeypatch.setattr(practice_cases, "ROOT", tmp_path)
    assert case_named(1).target_failure == (403, "permission_missing")
    rules = tmp_path / "practice_api/cases/development/case-001/case/case.toml"
    text = rules.read_text("utf-8")
    for other in ('"/message" = "a"', '"/code" = "permission_missing", "/message" = "a"'):
        rules.write_text(text.replace('"/code" = "permission_missing"', other), "utf-8")
        with pytest.raises(ValueError, match="must be a status and a `/code`"):
            case_named(1)


@pytest.mark.covers("SE-22")
@pytest.mark.parametrize("address", ["http://127.0.0.1:43128", "http://localhost:PORT"])
def test_another_program_is_not_approved(tmp_path, address):
    practice = case_named(1)
    with PracticeApi(practice.fault_file, tmp_path / "log") as api:
        port = api.address.rpartition(":")[2]
        address = address.replace("PORT", port)
        other = changed_case(tmp_path / "case", practice, *[("http://127.0.0.1:8000", address)] * 2)
        with pytest.raises(ScoringFailed, match="is not its practice API"):
            ScoringApproval(practice, api, load_case(other.folder))
        assert api.requests() == []


@pytest.mark.covers("SE-22")
@pytest.mark.parametrize(
    ("replaced_after", "left"), [("after", {"restored"}), ("confirm_applied", {"not_restored"})]
)
def test_another_program_at_the_same_address_gets_nothing(tmp_path, replaced_after, left):
    """Between two tests, and while a setting is changed. Then nobody has seen it put back."""
    others = []
    with prepared(case_named(1), 2, tmp_path, **quick()) as run:
        send = run.started.sender.send

        def then_replace(*given, **row):
            sent = send(*given, **row)
            is_now = row.get("purpose") == replaced_after and run.database.select("changes")
            if is_now and not others:
                others.append(replaced(run.api))
            return sent

        run.started.sender.send = then_replace
        with suppress(ScoringFailed):
            investigate(run.started, run.database, print, run.approval.answer)
        others[0].close()
        assert others[0].visits == 0
        with pytest.raises(ScoringFailed, match="has stopped"):
            run.approval.answer("A test in the failing setup that changes data.")
        with pytest.raises(Refused):
            run.approval.look_up("127.0.0.1", int(run.api.address.rpartition(":")[2]))
        assert {row["state"] for row in run.database.select("changes")} == left
        assert not [row for row in run.database.select("causes") if row["label"] == "Verified"]


def test_a_connection_to_any_other_place_is_refused(tmp_path):
    with prepared(case_named(1), 2, tmp_path) as run:
        port = int(run.api.address.rpartition(":")[2])
        assert run.approval.look_up("127.0.0.1", port) == ["127.0.0.1"]
        for host, other in (("127.0.0.1", port + 1), ("localhost", port), ("127.0.0.2", port)):
            with pytest.raises(Refused):
                run.approval.look_up(host, other)


def test_a_run_with_a_stopped_practice_api_is_no_result(tmp_path, monkeypatch):
    def stops_at_the_end(started, database, show, ask, model):
        investigate(started, database, show, ask, model)
        ask.__self__._api.process.kill()
        ask.__self__._api.process.wait()

    monkeypatch.setattr("evaluation.one_run.investigate", stops_at_the_end)
    with pytest.raises(ScoringFailed, match="stopped during the run"):
        run_once(case_named(1), 2, 1, None, tmp_path, **quick())


@pytest.mark.covers("SE-22")
@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('customer = "cust-', 'customer = "cust-9', "is not its practice API"),
        ("settings/orders_read", "settings/other", "is not in its fault file"),
        ("/settings/orders_read", "/admin/orders_read", "is not in its fault file"),
    ],
)
def test_only_what_the_fault_file_defines_is_approved(tmp_path, old, new, problem):
    changed = changed_case(tmp_path / "changed", case_named(1), (old, new))
    with (
        pytest.raises(ScoringFailed, match=problem),
        prepared(changed, 2, tmp_path / "run"),
    ):
        pass
    assert (tmp_path / "run" / "requests.jsonl").read_text() == ""


def test_an_unknown_question_gets_no_answer(tmp_path):
    (tmp_path / "run").mkdir()
    with prepared(case_named(4), 2, tmp_path / "run") as run:
        assert run.approval.answer("Are you sure that nothing was changed, and more?") is False
        for question in ("May I go on?", "yes", "", "Please do this now, in the failing setup: x"):
            with pytest.raises(ScoringFailed, match="does not know"):
                run.approval.answer(question)


def test_a_manual_change_is_really_made_and_undone(tmp_path):
    record = run_once(case_named(4), 2, 1, None, tmp_path, **quick())
    assert record.score["correct_diagnosis"] and record.score["verified"] == 1
    asked = [json.loads(line) for line in (tmp_path / "requests.jsonl").read_text().splitlines()]
    assert not [each for each in asked if each["method"] == "PUT" and "price_list" in each["path"]]


def test_a_manual_change_that_names_the_customer_is_made_and_undone(tmp_path):
    """whodiffit hides the ID in its question, and the scoring program must still know it."""
    texts = ["cust-4001", "cust-4001", "cust-4002", "cust-4002"] * 2  # to do and to undo, twice
    named = changed_case(
        tmp_path / "changed",
        case_named(4),
        *(("Open the admin page", f"For {customer}, open the admin page") for customer in texts),
    )
    (tmp_path / "run").mkdir()
    record = run_once(named, 2, 1, None, tmp_path / "run", **quick())
    assert record.score["correct_diagnosis"] and record.score["verified"] == 1
    with own_database(tmp_path / "run") as database:
        by_user = [row for row in database.select("changes") if row["made_by"] == "user"]
        assert "[CUSTOMER_B_ID]" in "".join(row["undo_steps"].text for row in by_user)
    assert by_user and {row["state"] for row in by_user} == {"restored"}


def test_an_unknown_question_is_never_covered_by_a_later_problem(tmp_path, monkeypatch):
    """Undoing can fail after it, and stops the case. The run is still no result of whodiffit."""

    def asks_and_stops(started, database, show, ask, model):
        with suppress(ScoringFailed):
            ask("May I go on?")
        investigate(started, database, show, ask, model)

    monkeypatch.setattr("evaluation.one_run.investigate", asks_and_stops)
    with pytest.raises(ScoringFailed, match="does not know"):
        run_once(case_named(1), 2, 1, None, tmp_path, **quick())


@pytest.mark.covers("SE-22")
def test_a_scoring_run_never_uses_the_database_of_the_user(tmp_path, empty_home_folder):
    run_once(case_named(1), 2, 1, None, tmp_path, **quick())
    assert not (empty_home_folder / ".whodiffit").exists()
    assert (tmp_path / ".whodiffit" / "whodiffit.db").exists()
    assert Path.home() == empty_home_folder
    with own_database(tmp_path) as database:
        assert [row["mode"] for row in database.select("cases")] == ["no-ai"]

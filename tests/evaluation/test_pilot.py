"""The command for the first paid runs. Here the provider is a stand-in, and the key is made up."""

import os
from typing import Any

import httpcore2
import pytest
import scripted_model
from practice_runs import Player, answer, case_named
from provider_network import KEY, TEXT, Network, contents, message, use

from evaluation import __main__ as commands
from evaluation import one_run
from evaluation.approval import ScoringFailed
from evaluation.schedule import named_records_in, records_in
from whodiffit import investigation
from whodiffit.agent.provider import KEY_NAME, CannotUseModel
from whodiffit.case import load_case
from whodiffit.compare import compare_setups

CASE = "case-012"
REFUSED = message(stop="refusal", stop_details={"type": "refusal", "category": "cyber"})


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    """Runs the command with these replies. Returns the connection, and what the user saw."""

    def start(*replies: Any, key: str = KEY, says_yes: bool = True) -> tuple[Network, str]:
        network, shown = Network(*replies), []

        def ask(question: str) -> bool:
            shown.append(question)
            return says_yes

        monkeypatch.setenv(KEY_NAME, "made-up-key-that-is-not-used")
        monkeypatch.setattr(investigation, "ApprovedNetwork", lambda *given: network(given[-1]))
        monkeypatch.setattr(commands.screen, "ask", ask)
        monkeypatch.setattr(commands.screen, "ask_secret", lambda _: key)
        monkeypatch.setattr(commands.screen, "show", shown.append)
        commands.pilot(CASE, tmp_path / "results")
        assert KEY_NAME not in os.environ  # the practice API started without it
        return network, "\n".join(shown)

    return start


def number_of_the_cause() -> str:
    practice = case_named(12)
    paths = [each.path for each in compare_setups(load_case(practice.folder))]
    ((cause,),) = practice.answer.causes
    return f"D{paths.index(cause) + 1}"


def test_the_pilot_runs_one_case_with_both_ai_versions(tmp_path, pilot):
    cause = number_of_the_cause()
    network, seen = pilot(
        message(TEXT | {"text": answer([cause], [cause])}),
        use("compare_setups", why="Look"),
        REFUSED,
        use("suggest_cause", why=KEY, units=[cause], quotes=[], suggested_fix="Change it"),
        use("run_test", why="Test it", action="test_cause", cause="C1"),
        message(TEXT | {"text": f"The cause is C1. {KEY}"}),
    )
    first, third = records_in(tmp_path / "results")
    assert (first.version, first.ai_calls, first.refusals) == (1, 1, 0)
    assert (third.version, third.ai_calls, third.refusals) == (3, 5, 1)
    for record in (first, third):
        assert record.score["correct_diagnosis"] and record.score["correct_repair"]
        assert record.cost_is_known and record.cost == 300 * record.ai_calls
    assert third.score["verified"] == 1 and third.score["false_verified"] == 0

    assert "$4.00" in seen and "75 minutes" in seen and "Both runs are finished." in seen
    assert "5, of which 1 refused" in seen and "$0.001500" in seen
    assert set(network.calls) == {("api.anthropic.com", 443)}
    for sent in network.sent:
        head, _, body = sent.partition(b"\r\n\r\n")
        assert head.count(KEY.encode()) == 1 and KEY.encode() not in body
    for text in [seen, *contents(tmp_path / "results").values()]:
        assert KEY not in text


def test_after_a_cost_that_is_not_known_the_second_run_does_not_start(tmp_path, pilot):
    lost = httpcore2.ReadError("lost")
    _, seen = pilot(message(TEXT, usage=None), lost, message(TEXT | {"text": answer([], [])}))
    (record,) = records_in(tmp_path / "results")
    assert record.version == 1 and record.cost == 2 * 645_000 + 300
    assert "confirm-cost" in seen and "at most, because the provider did not count" in seen


def test_nothing_is_shown_as_measured_if_a_run_did_not_finish(tmp_path, pilot, monkeypatch):
    def fails(*_: Any) -> None:
        raise OSError("made up")

    monkeypatch.setattr(one_run, "score_answer", fails)
    _, seen = pilot(message(TEXT | {"text": answer([], [])}))
    assert "Its real cost is not known. Its highest cost, $2.00, counts as spent" in seen
    assert "AI calls" not in seen and "tokens" not in seen and "confirm-cost" in seen


@pytest.mark.parametrize(
    ("given", "problem"),
    [
        ({"says_yes": False}, ScoringFailed),
        ({"key": ""}, ScoringFailed),
        ({"key": "two\nlines"}, CannotUseModel),
    ],
)
def test_without_a_yes_and_a_key_nothing_starts(tmp_path, pilot, given, problem):
    with pytest.raises(problem):
        pilot(**given)
    assert not (tmp_path / "results").exists()


def test_the_pilot_takes_only_development_cases(tmp_path, pilot, monkeypatch):
    monkeypatch.setattr("test_pilot.CASE", "case-999")
    with pytest.raises(ScoringFailed, match="no development case"):
        pilot()


# --- The check of all development and stress cases


@pytest.fixture
def check(tmp_path, monkeypatch):
    """One case in each group. `stops_at` is the run in which the user presses Ctrl-C."""
    player = Player(lambda practice: practice.name == "case-001")
    monkeypatch.setattr(
        commands, "names_of", {"development": ["case-001"], "stress": ["case-012"]}.get
    )
    monkeypatch.setattr(commands, "ai_model", lambda given, _: player)

    def start(dollars=10, minutes=1_000, stops_at=None, says_yes=True, cost=300) -> str:
        shown, started = [], []

        def ask(question: str) -> bool:
            shown.append(question)
            return says_yes

        def run(practice, version, repeat, model, folder, ai_key):
            assert ai_key == KEY
            started.append(practice.name)
            if len(started) == stops_at:
                raise KeyboardInterrupt
            return player.run(practice, version, repeat, model, folder)

        monkeypatch.setattr(scripted_model, "CENTS_5", cost)
        monkeypatch.setattr(commands, "run_once", run)
        monkeypatch.setattr(commands.screen, "ask", ask)
        monkeypatch.setattr(commands.screen, "ask_secret", lambda _: KEY)
        monkeypatch.setattr(commands.screen, "show", shown.append)
        commands.check(tmp_path / "results", dollars, minutes)
        start.runs = len(started)
        return "\n".join(shown)

    return start


def test_the_check_goes_on_after_a_stop_without_repeating_a_run(tmp_path, check):
    results = tmp_path / "results"
    seen = check(stops_at=8)  # version 2 of case 1 in the second repeat, so no AI call
    assert "0 of 18 runs are finished, and $0.000000 is used" in seen
    assert "It was stopped by hand" in seen and "7 of 18: case-001, version 1, repeat 2" in seen
    assert "**Unfinished.**" in (results / "report-stress.md").read_text()
    kept = {name: record for name, record in named_records_in(results) if record.state != "started"}
    assert len(kept) == 7

    seen = check()
    assert "7 of 18 runs are finished" in seen and "All runs are finished." in seen
    assert check.runs == 11
    after = dict(named_records_in(results))
    assert all(after[name] == record for name, record in kept.items())
    # Two reports, so that easy and difficult cases are never in one average.
    for group, own, other, correct in (
        ("development", "case-001", "case-012", "| Correct | 3 of 3 | 3 of 3 | 3 of 3 |"),
        ("stress", "case-012", "case-001", "| Correct | 0 of 3 | 3 of 3 | 3 of 3 |"),
    ):
        report = (results / f"report-{group}.md").read_text()
        assert f"# Result of the {group} cases" in report and "## Comparison" in report
        assert correct in report and own in report and other not in report
        assert "AI model: PC-7." in report

    seen = check()  # nothing is left, so it neither asks nor calls
    assert check.runs == 0 and "Start?" not in seen
    assert not any(KEY in text for text in contents(results).values())


def test_the_check_does_not_go_on_after_an_ai_run_was_cut_off(tmp_path, check):
    check(stops_at=3)
    seen = check()
    assert check.runs == 0
    assert "The final cost of 1-case-001-version-3-1 is not known" in seen


def test_the_limits_of_the_check_are_for_all_starts_together(tmp_path, check):
    seen = check(dollars=2, cost=400_000)
    assert check.runs == 2 and "money that is left is not enough" in seen
    seen = check(dollars=2, cost=400_000)
    assert check.runs == 0 and "$0.400000 is used" in seen
    with pytest.raises(ScoringFailed, match="budget"):
        check(dollars=9)


def test_the_check_starts_nothing_without_a_yes(tmp_path, check):
    with pytest.raises(ScoringFailed, match="Nothing was started"):
        check(says_yes=False)
    assert not (tmp_path / "results").exists()

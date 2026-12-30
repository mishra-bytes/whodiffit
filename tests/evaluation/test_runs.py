"""The three versions, their order and limits, and the result of all runs together."""

import json
import subprocess
import sys
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from practice_runs import NAMES, Clock, Player, answer, case_named, quick, words_that_give_it_away
from scripted_model import CENTS_5, SEARCH, ScriptedModel, asks, says
from terminal import at_a_terminal

from evaluation import __main__ as commands
from evaluation import one_run, schedule
from evaluation.approval import ScoringFailed
from evaluation.details import details_of, outcome, same_result
from evaluation.one_run import Record, own_database, run_once
from evaluation.practice_cases import ROOT, load_practice_case
from evaluation.schedule import (
    SPARE_SECONDS,
    Budget,
    Plan,
    confirm_cost,
    files_used,
    records_in,
    run_all,
)
from evaluation.summary import LIMITS_OF_THE_SET, markdown_of, summary_of
from whodiffit.agent.loop import Highest, ProviderFailed, TemporaryError
from whodiffit.case import load_case
from whodiffit.compare import compare_setups

PLENTY = Budget(cost=10**12, seconds=10**9)
RUN = 2_000_000  # what one run of version 1 or 3 can cost at most
HOUR = 3_600 + SPARE_SECONDS


def single(tmp_path, *script, number=1, **model):
    """One run of version 1 with these prepared replies."""
    played = ScriptedModel(*script, **{"context": 200_000} | model)
    return run_once(case_named(number), 1, 1, played, tmp_path, **quick()), played


# --- All development cases


@pytest.mark.covers("Rule 10")
def test_all_development_cases_give_the_numbers_worked_out_by_hand(tmp_path):
    """The player is right in the first seven cases. In the others, it is wrong or searches."""
    player = Player(lambda practice: int(practice.name[-3:]) <= 7)
    plan = Plan("development", tuple(NAMES), (1, 2, 3), 1, PLENTY)
    assert run_all(plan, player, tmp_path / "results", run=player.run) is None
    records = records_in(tmp_path / "results")
    assert len(records) == 42 and {each.state for each in records} == {"finished"}
    summary = summary_of(plan, records, None)

    def found(name: str) -> tuple:
        each = summary["averages"][name]
        return tuple(None if each[v] is None else round(each[v].average * 14, 6) for v in (1, 2, 3))

    # The search cannot test the only cause of case 10. In case 3, the player names one of two
    # independent causes, which is a right diagnosis and not the right repair.
    assert found("Correct diagnosis") == (7, 13, 13)
    # Case 5 is hidden at the provider. "None" is its right diagnosis, but it has no right repair.
    assert found("Correct repair") == (6, 12, 11)
    assert found("Rightly no firm answer, of cases without proof") == (14, 14, 14)  # both of them
    assert found("A correct Verified finding, of provable cases")[0] is None
    assert summary["averages"]["A correct Verified finding, of provable cases"][2].average == 1
    assert summary["averages"]["A correct Verified finding, of provable cases"][3].average == (
        pytest.approx(11 / 12)
    )
    assert found("First idea right") == (None, None, 6)
    assert found("The search was used") == (None, None, 8)
    assert found("AI calls") == (14, 0, 5 * 4 + 5 + 8 * 3)
    assert summary["cost"] == pytest.approx((14 + 49) * 0.05)
    assert summary["found_by"] == {"agent": 5, "search": 6, "nobody": 3}
    assert {v: (each["verified"], each["false"]) for v, each in summary["findings"].items()} == {
        2: (12, 0), 3: (11, 0),
    }  # fmt: skip
    main = {pair: each["Correct diagnosis"] for pair, each in summary["differences"].items()}
    assert main[3, 1].average == pytest.approx(6 / 14)
    assert main[3, 2].average == 0
    # Only the starting checks. Case 7 creates an order, which is removed after each reading.
    checks = {each.case: each.requests for each in records if each.version == 1}
    assert {name for name, count in checks.items() if count != 16} == {"case-007"}
    for each in records:
        started = each.requests - each.experiment_requests
        # The search and the agent check the two unchanged setups as version 1 does.
        assert started >= checks[each.case], (each.case, each.version)
        assert (each.experiment_requests > 0) == (each.version != 1), (each.case, each.version)
    agent = [each.tools for each in records if each.version == 3]
    assert sum(tools["compare_setups"] for tools in agent) == 14
    # Six proofs, and eight searches: in the seven wrong cases, and in case 5, which has no cause.
    assert sum(tools["run_test"] for tools in agent) == 6 + 8

    text = markdown_of(plan, summary, "PC-7", "2026-12-29")
    assert "| Correct diagnosis | 50.0% (" in text and "not applicable" in text

    sent = repr([request.messages for request in player.requests])
    for name in NAMES:
        for word in words_that_give_it_away(case_named(int(name[-3:]))):
            assert word not in sent, (name, word)


# --- Version 1


def test_the_single_prompt_gets_everything_complete_and_hidden(tmp_path):
    record, model = single(tmp_path, says(answer(["D1"], ["D1"], "firm")), number=12)
    (request,) = model.requests
    assert request.tools == () and request.most_output == 8_000
    practice = case_named(12)
    text = request.messages[0].text
    known = json.loads(text.partition("\n\n=== ")[0])
    assert known["results_when_checked_just_now"]["working"]["pass"] >= 8
    assert set(known["setups"]) == {"working", "failing"}
    assert {each["path"] for each in known["differences"]} == set(practice.names)
    for file in [*practice.folder.glob("logs/*"), *practice.folder.glob("docs/*")]:
        assert f"=== The file {file.parent.name}/{file.name}\n" in text
        ends = [line for line in file.read_text("utf-8").splitlines() if "cust-" not in line]
        assert all(line in text for line in ends)
    assert (record.answer["is_firm"], record.ai_calls, record.cost) == (True, 1, CENTS_5)
    assert record.reason == "The log says so." and record.score["verified"] is None


@pytest.mark.parametrize(
    ("replies", "calls", "is_right"),
    [
        (["```json\n{}\n```"], 1, True),
        (["cut off", '{"diagnosis": ["D1"]}', "{}"], 3, True),
        (["cut off", "no JSON", "certain"], 3, None),
        (["another ID", "one more field", "text around it"], 3, None),
        (["temporary", "a tool", "{}"], 3, True),
        (["final"], 1, None),
        (["wrong"], 1, False),  # a wrong answer is an answer, so there is no second try
        (["none"], 1, False),
    ],
)
def test_only_a_reply_that_cannot_be_used_is_asked_for_again(tmp_path, replies, calls, is_right):
    practice = case_named(1)
    listed = [each.path for each in compare_setups(load_case(practice.folder))]
    right = f"D{listed.index('/permissions/orders_read') + 1}"
    wrong = next(f"D{n}" for n in range(1, len(listed) + 1) if f"D{n}" != right)
    good = answer([right], [right])
    prepared = {
        "{}": says(good),
        "```json\n{}\n```": says(f"```json\n{good}\n```"),
        "cut off": says(good, is_complete=False),
        "certain": says(answer([right], [right], "certain")),
        "another ID": says(answer(["D99"], [right])),
        "one more field": says(good.replace("{", '{"more": 1, ', 1)),
        "text around it": says(f"Here it is: {good}"),
        "temporary": TemporaryError(),
        "a tool": asks(SEARCH, text=good),
        "final": ProviderFailed(),
        "wrong": says(answer([wrong], [wrong])),
        "none": says(answer([], [])),
    }
    spare = says(good)
    record, model = single(tmp_path, *(prepared.get(each, says(each)) for each in replies), spare)
    assert record.ai_calls == len(model.requests) == calls
    assert len({repr(each) for each in model.requests}) == 1  # nothing is cut or added
    assert record.answer["diagnosis"] == {
        True: ["/permissions/orders_read"], None: None,
        False: [listed[int(wrong[1:]) - 1]] if replies == ["wrong"] else [],
    }[is_right]  # fmt: skip
    assert record.score["correct_diagnosis"] == bool(is_right)
    failed = sum(each in ("temporary", "final") for each in replies)
    assert record.cost == (calls - failed) * CENTS_5 + failed * 400_000


def test_the_single_prompt_has_the_same_spending_limit_as_the_agent(tmp_path):
    high = {"highest": lambda number: Highest(20_000, 900_000)}
    bad = [says("no", cost=900_000)] * 2
    record, model = single(tmp_path, *bad, says("never asked"), **high)
    assert (record.ai_calls, record.cost, record.answer["diagnosis"]) == (2, 1_800_000, None)


def test_a_reply_without_a_cost_costs_all_that_was_reserved(tmp_path):
    record, _ = single(tmp_path, says(answer([], []), cost=None))
    assert (record.cost, record.answer["diagnosis"]) == (400_000, [])


def test_each_try_of_the_single_prompt_reserves_its_own_highest_cost(tmp_path):
    prices = {"highest": lambda number: Highest(20_000, 1_000_000 if number == 1 else 1_200_000)}
    record, _ = single(tmp_path, says("no", cost=950_000), says("never asked"), **prices)
    assert (record.ai_calls, record.cost) == (1, 950_000)  # $1.20 does not fit in what is left


def test_a_call_that_cost_more_than_its_highest_cost_ends_the_run(tmp_path):
    record, _ = single(tmp_path, says(answer([], []), cost=400_001), says("never asked"))
    assert record.cost_rule_was_wrong and record.answer["diagnosis"] is None


@pytest.mark.parametrize("odd", ["", "\\ud800", "\ud800", "\0"])
def test_what_the_single_prompt_writes_is_saved_without_secrets(tmp_path, odd):
    """Half of a character cannot be sent or saved, so it is a reply that cannot be used."""
    token = case_named(1).fault.customers.working.token
    text = answer([], []).replace("The log says so.", f"Use {token}{odd}")
    record, _ = single(tmp_path, *[says(text)] * 3)
    with own_database(tmp_path) as database:
        rows = database.select("steps", kind="reply")
    assert len(rows) == (3 if odd else 1)
    assert all(token not in row["content_json"].text for row in rows)
    assert record.reason == (None if odd else "Use [CUSTOMER_A_TOKEN]")


def test_a_case_that_does_not_fit_stops_everything_before_the_first_run(tmp_path):
    plan = Plan("development", ("case-001",), (1, 2), 1, PLENTY)
    runs = FakeRuns()
    just_fits = ScriptedModel(context=32_000)  # 24,000 of input and 8,000 of output
    assert run_all(plan, just_fits, tmp_path / "fits", run=runs) is None
    assert len(runs.done) == 2 and just_fits.requests == []
    for model in (ScriptedModel(context=31_999), ScriptedModel(highest=lambda number: None)):
        folder = tmp_path / str(model.context)
        with pytest.raises(ScoringFailed, match="does not fit|cannot be worked out"):
            run_all(plan, model, folder, run=runs)
        assert records_in(folder) == [] and model.requests == []
    assert len(runs.done) == 2


# --- The order, and the limits on money and time


class FakeRuns:
    """Each run takes no time and costs what the test says."""

    def __init__(self, cost: int = 0, seconds: float = 0, errors: dict | None = None):
        self.done: list[tuple] = []
        self._cost, self._seconds, self._errors = cost, seconds, errors or {}

    def __call__(self, practice, version, repeat, model, folder) -> Record:
        self.done.append((repeat, practice.name, version))
        if error := self._errors.pop(len(self.done), None):
            raise error
        cost = 0 if version == 2 else self._cost
        run = scored_run(practice.name, version, repeat)
        return replace(run, kind=practice.answer.kind, cost=cost, seconds=self._seconds)


@pytest.fixture
def no_check(monkeypatch):
    monkeypatch.setattr(schedule, "check_before_scoring", lambda *_: None)


def test_every_case_and_version_finishes_a_repeat_before_the_next_one(tmp_path, no_check):
    plan = Plan("development", tuple(NAMES), (1, 2, 3), 3, PLENTY)
    runs = FakeRuns()
    assert run_all(plan, ScriptedModel(), tmp_path, run=runs) is None
    assert runs.done == [
        (repeat, name, version)
        for repeat in (1, 2, 3) for name in NAMES for version in (1, 2, 3)
    ]  # fmt: skip
    assert len(runs.done) == 126
    assert run_all(plan, ScriptedModel(), tmp_path, run=runs) is None
    assert len(runs.done) == 126  # nothing is run twice


@pytest.mark.parametrize(
    ("budget", "used", "started"),
    [
        (Budget(2 * RUN, 2 * HOUR), (0, 0), 2),
        (Budget(RUN + 1_000_000, 10**6), (1_000_000, 0), 2),
        (Budget(RUN + 999_999, 10**6), (1_000_000, 0), 1),
        (Budget(RUN - 1, 10**6), (0, 0), 0),
        (Budget(10**9, HOUR - 1), (0, 0), 0),
        (Budget(10**9, HOUR + 100), (0, 100), 2),
        (Budget(10**9, HOUR + 99), (0, 100), 1),
    ],
)
def test_a_run_starts_only_if_all_that_it_can_take_still_fits(
    tmp_path, no_check, budget, used, started
):
    plan = Plan("development", ("case-001",), (1, 3), 1, budget)
    runs = FakeRuns(*used)
    ended = run_all(plan, ScriptedModel(), tmp_path, run=runs)
    assert len(runs.done) == started
    assert (ended is None) == (started == 2)
    summary = summary_of(plan, records_in(tmp_path), ended)
    assert (summary["averages"] is None) == (started < 2)
    text = markdown_of(plan, summary, "PC-7", "today") if started == 2 else ""
    assert "Unfinished" not in text


def test_the_search_needs_no_money_but_time(tmp_path):
    plan = Plan("development", ("case-001",), (2,), 2, Budget(0, 2 * HOUR))
    assert run_all(plan, None, tmp_path / "enough", run=FakeRuns()) is None
    runs = FakeRuns()
    short = replace(plan, budget=Budget(0, HOUR - 1))
    assert "time" in run_all(short, None, tmp_path / "short", run=runs)
    assert runs.done == []
    with pytest.raises(ScoringFailed, match="need an AI model"):
        run_all(replace(plan, versions=(1, 2, 3)), None, tmp_path / "no model", run=runs)


def test_only_a_run_of_which_the_scoring_program_failed_is_repeated(tmp_path, no_check):
    plan = Plan("development", ("case-001", "case-002"), (3,), 1, PLENTY)
    runs = FakeRuns(cost=100, errors={1: OSError("disk full")})
    assert "not known" in run_all(plan, ScriptedModel(), tmp_path, run=runs)
    confirm_cost(tmp_path, "1-case-001-version-3-1", 300)
    assert run_all(plan, ScriptedModel(), tmp_path, run=runs) is None
    assert [name for _, name, _ in runs.done] == ["case-001", "case-001", "case-002"]
    records = records_in(tmp_path)
    assert sum(each.cost for each in records) == 300 + 200
    summary = summary_of(plan, records, None)
    assert summary["is_complete"]
    assert summary["failed"] == [[1, "case-001", 3, "OSError: disk full"]]


def test_a_run_that_fails_twice_ends_the_scoring(tmp_path, no_check):
    plan = Plan("development", ("case-001",), (3,), 1, PLENTY)
    runs = FakeRuns(errors={1: OSError("a"), 2: OSError("b")})
    for attempt in (1, 2):
        assert "not known" in run_all(plan, ScriptedModel(), tmp_path, run=runs)
        confirm_cost(tmp_path, f"1-case-001-version-3-{attempt}", 0)
    ended = run_all(plan, ScriptedModel(), tmp_path, run=runs)
    assert "failed 2 times" in ended and len(runs.done) == 2


def test_a_stop_in_the_middle_counts_everything_that_the_run_could_take(tmp_path, no_check):
    plan = Plan("development", ("case-001",), (3,), 1, Budget(2 * RUN - 1, 10**6))
    with pytest.raises(KeyboardInterrupt):
        run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns(errors={1: KeyboardInterrupt()}))
    (record,) = records_in(tmp_path)
    assert (record.state, record.cost, record.seconds) == ("started", RUN, HOUR)
    runs = FakeRuns()
    assert "not known" in run_all(plan, ScriptedModel(), tmp_path, run=runs)
    confirm_cost(tmp_path, "1-case-001-version-3-1", RUN)
    assert "money" in run_all(plan, ScriptedModel(), tmp_path, run=runs)
    assert runs.done == []


def test_a_case_can_be_corrected_until_the_first_run_starts(tmp_path, monkeypatch):
    plan, answers = Plan("development", ("case-001",), (1,), 1, PLENTY), ["is wrong", None]

    def check(*_):
        if problem := answers.pop(0):
            raise ScoringFailed(problem)

    monkeypatch.setattr(schedule, "check_before_scoring", check)
    with pytest.raises(ScoringFailed, match="is wrong"):
        run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns())
    monkeypatch.setattr(schedule, "fingerprint", lambda files: "the corrected case")
    assert run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns()) is None


def test_a_stop_before_a_run_is_saved_does_not_stop_the_next_ones(tmp_path, no_check, monkeypatch):
    plan, save = Plan("development", ("case-001",), (3,), 1, PLENTY), schedule.save

    def stopped(*_):
        monkeypatch.setattr(schedule, "save", save)
        raise KeyboardInterrupt

    monkeypatch.setattr(schedule, "save", stopped)
    runs = FakeRuns()
    with pytest.raises(KeyboardInterrupt):
        run_all(plan, ScriptedModel(), tmp_path, run=runs)
    assert run_all(plan, ScriptedModel(), tmp_path, run=runs) is None
    assert len(runs.done) == len(records_in(tmp_path)) == 1


@pytest.mark.parametrize(
    ("what", "version", "is_known"),
    [
        ({"state": "failed"}, 3, False),
        ({"state": "started"}, 1, False),
        ({"calls_without_usage": 1}, 3, False),
        ({}, 3, True),
        ({"calls_without_usage": 0}, 2, True),
    ],
)
def test_no_run_starts_after_one_whose_cost_is_not_known(
    tmp_path, no_check, what, version, is_known
):
    plan = Plan("development", ("case-001", "case-002"), (version,), 1, PLENTY)
    runs, done = FakeRuns(cost=100), f"1-case-001-version-{version}-1"

    def run(*given):
        return replace(runs(*given), **(what if len(runs.done) == 1 else {}))

    ended = run_all(plan, ScriptedModel(), tmp_path, run=run)
    assert (ended is None) == is_known
    if is_known:
        with pytest.raises(ScoringFailed, match="No run with the name"):
            confirm_cost(tmp_path, done, 100)
        return
    assert done in ended and len(runs.done) == 1
    assert run_all(plan, ScriptedModel(), tmp_path, run=run) == ended and len(runs.done) == 1
    confirm_cost(tmp_path, done, 70)
    assert run_all(plan, ScriptedModel(), tmp_path, run=run) is None
    assert records_in(tmp_path)[0].cost == 70


def test_a_failed_run_without_ai_has_a_known_cost(tmp_path):
    plan = Plan("development", ("case-001",), (2,), 1, PLENTY)
    runs = FakeRuns(errors={1: OSError("a")})
    assert run_all(plan, None, tmp_path, run=runs) is None and len(runs.done) == 2


def test_a_call_that_cost_too_much_is_found_also_if_its_run_then_fails(
    tmp_path, no_check, monkeypatch
):
    plan = Plan("development", ("case-001",), (1, 3), 1, PLENTY)
    model = ScriptedModel(says(answer([], []), cost=400_001), context=200_000)

    def breaks(*_):
        raise OSError("disk full")

    monkeypatch.setattr(one_run, "score_answer", breaks)
    run = partial(run_once, **quick())
    assert "not known" in run_all(plan, model, tmp_path, run=run)
    confirm_cost(tmp_path, "1-case-001-version-1-1", 400_001)
    assert "rule for this model is wrong" in run_all(plan, model, tmp_path, run=run)
    assert len(model.requests) == 1


def test_a_confirmed_cost_above_the_highest_one_stops_the_scoring(tmp_path, no_check):
    plan = Plan("development", ("case-001",), (3,), 1, PLENTY)
    run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns(errors={1: OSError("a")}))
    confirm_cost(tmp_path, "1-case-001-version-3-1", RUN + 1)
    ended = run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns())
    assert "rule for this model is wrong" in ended


@pytest.mark.parametrize("dollars", ["0.35", "-1", "much", "nan"])
def test_only_a_person_at_a_terminal_can_confirm_a_cost(tmp_path, no_check, dollars):
    plan, name = Plan("development", ("case-001",), (3,), 1, PLENTY), "1-case-001-version-3-1"
    run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns(errors={1: OSError("a")}))
    command = [sys.executable, "-m", "evaluation", "confirm-cost", "--", tmp_path, name, dollars]
    nobody = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert nobody.returncode == 1 and not records_in(tmp_path)[0].cost_is_known
    seen = at_a_terminal(command, [("means no.", "yes\n")])
    (record,) = records_in(tmp_path)
    if dollars == "0.35":
        assert "This is saved." in seen and (record.cost, record.cost_is_known) == (350_000, True)
    else:
        assert "must be a number" in seen and record.cost == RUN


def test_a_wrong_cost_rule_stops_the_scoring(tmp_path, no_check):
    plan = Plan("development", ("case-001",), (1, 3), 1, PLENTY)
    runs = FakeRuns()
    ended = run_all(
        plan, ScriptedModel(), tmp_path,
        run=lambda *given: replace(runs(*given), cost_rule_was_wrong=True),
    )  # fmt: skip
    assert "rule for this model is wrong" in ended and len(runs.done) == 1


def test_nothing_may_change_after_the_first_run(tmp_path, no_check, monkeypatch):
    plan = Plan("development", ("case-001", "case-002"), (3,), 1, PLENTY)
    results = tmp_path / "results"
    run_all(plan, ScriptedModel(), results, run=FakeRuns())
    other = ScriptedModel()
    other.settings = {"effort": "low"}
    for changed, model in (
        (replace(plan, cases=("case-001",)), ScriptedModel()),
        (replace(plan, repeats=3), ScriptedModel()),
        (replace(plan, budget=Budget(1, 1)), ScriptedModel()),
        (plan, other),
    ):
        with pytest.raises(ScoringFailed, match="changed after the first run"):
            run_all(changed, model, results, run=FakeRuns())
    monkeypatch.setattr(schedule, "fingerprint", lambda files: "another program")
    with pytest.raises(ScoringFailed, match="files"):
        run_all(plan, ScriptedModel(), results, run=FakeRuns())
    (tmp_path / "used").mkdir()
    (tmp_path / "used" / "notes.txt").touch()
    with pytest.raises(ScoringFailed, match="not empty"):
        run_all(plan, ScriptedModel(), tmp_path / "used", run=FakeRuns())


def test_the_reports_are_not_written_again_for_other_cases(tmp_path, no_check, monkeypatch):
    """All runs are there, so nothing starts. Without a case, the result would look better."""
    sets = {"development": ["case-001", "case-002"], "stress": ["stress-001"]}
    monkeypatch.setattr(commands, "names_of", sets.get)
    cases, budget = ("case-001", "case-002", "stress-001"), Budget(900_000_000, 600_000)
    monkeypatch.setattr(commands, "details_of", lambda *_: "")
    plan = Plan("development", cases, (1, 2, 3), 3, budget)
    assert run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns()) is None
    commands.check(tmp_path, 900, 10_000)
    report = tmp_path / "report-development.md"
    before = report.read_text("utf-8")
    sets["development"].pop()
    with pytest.raises(ScoringFailed, match="changed after the first run started: cases"):
        commands.check(tmp_path, 900, 10_000)
    assert report.read_text("utf-8") == before


def test_the_saved_settings_depend_on_every_file_that_decides_a_result():
    files = {str(file.relative_to(ROOT)) for file in files_used("development")}
    assert files >= {
        "uv.lock", "whodiffit/runner/proof.py", "whodiffit/agent/instructions/revision-1.txt",
        "evaluation/run_score.py", "evaluation/single-prompt-1.txt", "practice_api/shop.py",
        "practice_api/cases/development/case-001/case/case.toml",
        "evaluation/answers/development/case-001.toml",
    }  # fmt: skip
    assert not any("scoring" in file.split("/") for file in files)


def test_the_saved_settings_depend_on_the_stress_cases_only_if_they_run():
    def used(*sets):
        return {str(file.relative_to(ROOT)) for file in files_used(*sets)}

    case = "practice_api/cases/stress/stress-001/fault.toml"
    assert case in used("development", "stress") and case not in used("development")
    assert load_practice_case("development", "stress-001").fault_file == ROOT / case


def test_a_stop_by_hand_writes_no_report_for_other_cases(tmp_path, no_check, monkeypatch):
    sets = {"development": ["case-001", "case-002"], "stress": ["stress-001"]}
    monkeypatch.setattr(commands, "names_of", sets.get)
    monkeypatch.setattr(commands, "model_and_key", lambda: (ScriptedModel(), "made-up"))
    monkeypatch.setattr(commands.screen, "ask", lambda _: True)
    plan = Plan("development", ("case-001", "case-002", "stress-001"), (1, 2, 3), 3,
                Budget(900_000_000, 600_000))  # fmt: skip
    with pytest.raises(KeyboardInterrupt):
        run_all(plan, ScriptedModel(), tmp_path, run=FakeRuns(errors={13: KeyboardInterrupt()}))
    sets["development"].pop()

    def stopped(*_: Any) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(commands, "run_all", stopped)
    with pytest.raises(ScoringFailed, match="changed after the first run started: cases"):
        commands.check(tmp_path, 900, 10_000)
    assert not (tmp_path / "report-development.md").exists()


def test_a_change_between_two_runs_stops_the_scoring(tmp_path, no_check, monkeypatch):
    plan = Plan("development", ("case-001",), (3,), 3, PLENTY)
    runs = FakeRuns()

    def change(*given: Any) -> Record:
        monkeypatch.setattr(schedule, "fingerprint", lambda files: "another program")
        return runs(*given)

    with pytest.raises(ScoringFailed, match="files"):
        run_all(plan, ScriptedModel(), tmp_path, run=change)
    assert len(runs.done) == 1


def test_a_run_has_exactly_the_limits_that_were_reserved(tmp_path):
    practice = case_named(1)
    other = replace(practice, limits=replace(practice.limits, ai_cost=1))
    with pytest.raises(ScoringFailed, match="limits"):
        run_once(other, 2, 1, None, tmp_path, **quick())


def test_two_scoring_programs_cannot_use_the_same_results(tmp_path, no_check):
    plan = Plan("development", ("case-001",), (3,), 1, PLENTY)
    inner = FakeRuns()

    def outer(*given: Any) -> Record:
        with pytest.raises(ScoringFailed, match="Another scoring program"):
            run_all(plan, ScriptedModel(), tmp_path, run=inner)
        return FakeRuns()(*given)

    assert run_all(plan, ScriptedModel(), tmp_path, run=outer) is None
    assert inner.done == [] and len(records_in(tmp_path)) == 1


# --- What the result says


def scored_run(name: str, version: int, repeat: int, **more) -> Record:
    score = {
        "correct_diagnosis": True, "correct_repair": True, "diagnosis_with_extras": False,
        "repair_with_extras": False, "is_firm": True, "correct_no_firm_answer": None,
        "verified": None if version == 1 else 1, "false_verified": None if version == 1 else 0,
        "has_correct_verified": None if version == 1 else True,
        "false_could_not_be_removed": None if version == 1 else 0,
        "ideas": 1 if version == 3 else None, "found_by": "agent" if version == 3 else None,
        "correct_first_idea": True if version == 3 else None,
    }  # fmt: skip
    changed = {key: more.pop(key) for key in [*more] if key in score}
    record = Record(name, "One cause", version, repeat, "finished", 0, 1.0, end="finished")
    return replace(record, score=score | changed, **more)


def all_runs(plan: Plan) -> list[Record]:
    return [scored_run(name, version, repeat) for repeat, name, version in plan.slots()]


TWO = Plan("development", ("case-001", "case-007"), (1, 2, 3), 3, PLENTY)


def test_a_missing_run_leaves_no_averages(tmp_path):
    records = [each for each in all_runs(TWO) if (each.repeat, each.version) != (3, 3)]
    summary = summary_of(TWO, records, "The time that is left is not enough for the next run.")
    assert summary["averages"] is summary["differences"] is summary["by_kind"] is None
    text = markdown_of(TWO, summary, "PC-7", "today")
    assert "**Unfinished.** The time that is left" in text and "2 of 18 runs are missing" in text
    assert "## Averages" not in text and "## Verified findings" in text


def test_a_failed_run_is_only_in_the_totals_and_the_report_says_so():
    records = all_runs(TWO)
    before = summary_of(TWO, records, None)
    failed = replace(records[0], state="failed", cost=2_000_000, score=None, failure="disk full")
    after = summary_of(TWO, [failed, *records], None)
    assert after["cost"] == pytest.approx(before["cost"] + 2)
    assert after["averages"] == before["averages"]
    text = markdown_of(TWO, after, "PC-7", "today")
    assert "cost at most $2.00 and took at most" in text
    assert "at most" not in markdown_of(TWO, before, "PC-7", "today")
    assert "Its full time is in the total above, and its highest cost too" in text
    assert "The reason: disk full" in text


def test_what_the_provider_did_not_count_is_not_shown_as_measured(tmp_path):
    record, _ = single(tmp_path, TemporaryError(), says(answer([], []), cost=None, usage={}))
    assert (record.ai_calls, record.calls_without_usage, record.cost) == (2, 2, 800_000)
    assert single(tmp_path / "counted", says(answer([], [])))[0].calls_without_usage == 0
    plan = Plan("development", ("case-001",), (1,), 1, PLENTY)
    text = markdown_of(plan, summary_of(plan, [record], None), "PC-7", "today")
    assert "cost at most $0.80 and took " in text and "took at most" not in text
    assert "2 AI calls of version 1 came back without a token count" in text


def test_no_verified_finding_is_not_a_share_of_zero():
    records = [
        replace(each, score=each.score | {"verified": 0, "has_correct_verified": False})
        if each.version == 2 else each
        for each in all_runs(TWO)
    ]  # fmt: skip
    summary = summary_of(TWO, records, None)
    assert summary["findings"][2]["false_share"] is None
    assert summary["findings"][3]["false_share"] == 0
    text = markdown_of(TWO, summary, "PC-7", "today")
    assert "| 2. Search without AI | 0 | 0 | not applicable | 0 | 0 |" in text
    assert "does not mean that they are impossible" in text


def test_false_findings_and_different_searches_are_in_the_report():
    records = all_runs(TWO)
    for each in records:
        if (each.version, each.case) == (3, "case-001") and each.repeat < 3:
            each.score |= {"verified": 3, "false_verified": 2}
        if (each.version, each.repeat, each.case) == (2, 2, "case-007"):
            each.end, each.stop_reason = "stopped", "The time limit of this case is reached."
    summary = summary_of(TWO, records, None)
    assert summary["findings"][3] == {
        "verified": 10, "false": 4, "false_share": 0.4, "cases_with_a_false_one": 1,
        "false_could_not_be_removed": 0,
    }  # fmt: skip
    assert summary["search_differs"] == ["case-007"]
    text = markdown_of(TWO, summary, "PC-7", "today")
    assert "**To explain before this is published:**" in text and "case-007" in text
    assert "Version 2 stopped early at case-007, repeat 2: The time limit" in text
    assert "impossible" not in text


@pytest.mark.parametrize(
    ("version", "is_correct", "named", "expected"),
    [
        (1, True, ["/a"], "correct"),
        (1, True, [], "correct"),  # the cause is hidden at the provider
        (1, False, ["/a"], "wrong"),
        (1, False, [], "wrong"),  # it says that no difference is the cause
        (1, False, None, "unavailable"),
        (2, True, [], "correct"),
        (2, False, [], "unavailable"),
        (3, False, [], "unavailable"),
        (3, False, ["/a"], "wrong"),
    ],
)
def test_a_diagnosis_is_correct_wrong_or_unavailable(version, is_correct, named, expected):
    run = scored_run("case-001", version, 1, correct_diagnosis=is_correct)
    run.answer = {"diagnosis": named, "repair": None, "is_firm": False}
    assert outcome(run) == expected


def test_the_details_count_every_run_of_every_case():
    records = []
    for each in all_runs(TWO):
        each.answer = {"diagnosis": ["/a"], "repair": ["/a"], "is_firm": True}
        each.requests, each.experiment_requests = 50, 0 if each.version == 1 else 34
        records.append(each)
    first, second = [r for r in records if (r.version, r.case) == (3, "case-007")][:2]
    first.score |= {"correct_diagnosis": False, "is_firm": False, "correct_no_firm_answer": True,
                    "verified": 2, "false_verified": 1, "has_correct_verified": None}  # fmt: skip
    first.tokens, first.ai_calls, first.refusals = {"input": 4, "reused": 1_000, "output": 7}, 5, 1
    first.tools, first.cost = {"compare_setups": 1, "search_evidence": 2, "run_test": 3}, 1_234
    second.end = "stopped"
    lost = records.pop()  # version 3 of case 7, the last repeat
    records.append(replace(lost, state="failed", score=None))
    text = details_of(TWO, records)
    for line in (
        "| Correct | 6 of 6 | 6 of 6 | 4 of 5 |",
        "| Wrong | 0 of 6 | 0 of 6 | 1 of 5 |",
        "| Unavailable | 0 of 6 | 0 of 6 | 0 of 5 |",
        "| Not firm | 0 of 6 | 0 of 6 | 1 of 5 |",
        "| Rightly not firm, of cases without proof | not applicable | not applicable | 1 of 1 |",
        "| Causes labelled Verified | not applicable | 6 | 6 |",
        "| Falsely Verified | not applicable | 0 of 6 | 1 of 6 |",
        "| Runs with a correct one, of provable cases | not applicable | 6 of 6 | 4 of 4 |",
        "| Runs still missing | 0 | 0 | 1 |",
        "| Attempts that failed | 0 | 0 | 1 |",
        "| Stopped early | 0 | 0 | 1 |",
        "| AI calls | 0 | 0 | 5 |",
        "| Refused by the provider | 0 | 0 | 1 |",
        "| Tokens: reused | 0 | 0 | 1,000 |",
        "| Requests in starting checks | 300 | 96 | 80 |",
        "| Requests in experiments | 0 | 204 | 170 |",
        "| Agent asked to look something up | 0 | 0 | 3 |",
        "| Agent asked for a test | 0 | 0 | 3 |",
        "| case-007 | One cause | 3 | 2 | 1 | 1 | 0 | 1 | 3 | 1 | 1 | 1 | 5 | 1,004 | 7 | 32 | 68 "
        "| $0.001234 | 2 |",
    ):
        assert line in text, line
    assert "no validation with real failures of real APIs" in text
    assert "fewer requests" not in text and "Runs are missing, so nothing is compared." in text
    complete = [replace(r, requests=9) for r in all_runs(TWO)]
    assert "fewer requests" in details_of(TWO, complete)
    assert "fewer requests" not in details_of(TWO, [*complete[:-1], complete[2]])  # one twice


def test_requests_are_compared_only_where_both_proved_a_right_cause():
    """A run that stops early sends less. That is no saving."""
    records = [replace(each, requests=100) for each in all_runs(TWO) if each.version != 3]
    for repeat, requests, proved in ((1, 60, True), (2, 90, True), (3, 5, False)):
        run = scored_run("case-001", 3, repeat)
        score = run.score | {"has_correct_verified": proved}
        records.append(replace(run, requests=requests, score=score))
    nothing = scored_run("case-007", 3, 1)
    records.append(replace(nothing, score=nothing.score | {"has_correct_verified": False}))
    text = same_result(records)
    assert "| case-001 | 100.0 | 75.0 |" in text and "case-007" not in text
    assert "In these 1 cases together, whodiffit sent 25.0% fewer requests" in text
    assert same_result(records[:3]) == "There is no such case."


def test_the_result_of_the_scoring_cases_says_what_they_cannot_show():
    plan = replace(TWO, case_set="scoring")
    text = markdown_of(plan, summary_of(plan, all_runs(plan), None), "PC-7", "today")
    assert all(each in text for each in LIMITS_OF_THE_SET) and len(LIMITS_OF_THE_SET) == 4
    document = " ".join((schedule.ROOT / "docs/TESTING.md").read_text("utf-8").split())
    assert all(each in document for each in LIMITS_OF_THE_SET)


def test_whodiffit_failing_is_a_result_of_the_run(tmp_path):
    """Such as an error in the program. It is not repeated until it looks better."""

    class Broken(ScriptedModel):
        def reply(self, request, seconds):
            raise ZeroDivisionError

    record = run_once(case_named(1), 3, 1, Broken(context=200_000), tmp_path, **quick())
    assert (record.state, record.end) == ("finished", "stopped")
    assert record.stop_reason == "The program had an error."
    assert record.score["correct_diagnosis"] is False and record.cost == 400_000


def test_a_call_of_a_tool_without_its_form_is_no_error_of_the_scoring_program(tmp_path):
    """Otherwise the run would be repeated, and the agent would get a second chance."""
    model = ScriptedModel(asks(("run_test", [])), ProviderFailed())
    record = run_once(case_named(1), 3, 1, model, tmp_path, **quick())
    assert (record.end, record.ai_calls, record.used_the_search) == ("stopped", 2, False)
    assert not record.score["correct_diagnosis"]


def test_the_time_of_a_run_has_the_stop_of_the_practice_api_in_it(tmp_path, monkeypatch):
    clock, stop = Clock(), one_run.PracticeApi.__exit__

    def slow(*given: Any) -> None:
        stop(*given)
        clock.sleep(9_000)

    monkeypatch.setattr(one_run.PracticeApi, "__exit__", slow)
    clocks = {"clock": clock.elapsed, "now": clock.now, "sleep": clock.sleep}
    assert run_once(case_named(1), 2, 1, None, tmp_path, **clocks).seconds > 9_000


def test_the_folder_of_the_results_can_be_named_from_here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("results").mkdir()
    with own_database(Path("results")):
        assert (tmp_path / "results" / ".whodiffit" / "whodiffit.db").exists()


def test_a_run_needs_its_own_new_folder(tmp_path):
    run = partial(run_once, case_named(1), 2, 1, None, tmp_path, **quick())
    first = run()
    with pytest.raises(FileExistsError):
        run()
    (tmp_path / "again").mkdir()
    again = run_once(case_named(1), 2, 2, None, tmp_path / "again", **quick())
    assert (first.answer, first.labels, first.requests) == (
        again.answer, again.labels, again.requests,
    )  # fmt: skip

"""Runs one practice case once with one of the three versions (docs/TESTING.md section 7.1).

Every run has its own folder, with a fresh practice API and an empty database. Nothing from another
run or from a real case is in it, and everything in it can be published.
"""

import json
import os
import shutil
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from evaluation.approval import ScoringApproval, ScoringFailed
from evaluation.practice_cases import PracticeCase
from evaluation.run_score import FinalAnswer, final_answer, score_answer, score_findings
from evaluation.single_prompt import NO_ANSWER, ask_single_prompt, check_it_fits, request_for
from practice_api.launcher import PracticeApi
from whodiffit.agent.loop import COST_TOO_HIGH, Model
from whodiffit.case import ROLES, load_case
from whodiffit.db import Database, open_database
from whodiffit.investigation import Started, investigate, start_case, tools_with_consent
from whodiffit.limits import elapsed
from whodiffit.runner.runner import CaseStopped

type Version = Literal[1, 2, 3]

VERSION_NAMES: dict[Version, str] = {1: "One AI prompt", 2: "Search without AI", 3: "whodiffit"}
IN_THE_CASE_FILES = "http://127.0.0.1:8000"  # replaced by the address of this run


@dataclass(frozen=True)
class Prepared:
    """A case just before its first request."""

    started: Started
    database: Database
    api: PracticeApi
    approval: ScoringApproval


@contextmanager
def prepared(
    practice: PracticeCase, version: Version, folder: Path, **clocks: Callable
) -> Iterator[Prepared]:
    """A copy of the case for a new practice API, with an empty database in this folder."""
    shutil.copytree(practice.folder, folder / "case")
    customers = practice.fault.customers
    with PracticeApi(practice.fault_file, folder / "requests.jsonl") as api:
        rules = folder / "case" / "case.toml"
        rules.write_text(rules.read_text("utf-8").replace(IN_THE_CASE_FILES, api.address), "utf-8")
        case = load_case(folder / "case")
        if case.rules.limits.values() != practice.limits:
            raise ScoringFailed(f"The limits of {practice.name} are not those that were reserved.")
        approval = ScoringApproval(practice, api, case)
        credentials = {
            case.rules.targets["working"].credential.name: customers.working.token,
            case.rules.targets["failing"].credential.name: customers.failing.token,
        }
        with own_database(folder) as database:
            mode: Literal["ai", "no-ai"] = "no-ai" if version == 2 else "ai"
            started = start_case(
                case,
                database,
                credentials,
                approval.answer,
                mode=mode,
                lookup=approval.look_up,
                **clocks,
            )
            yield Prepared(started, database, api, approval)


@contextmanager
def own_database(folder: Path) -> Iterator[Database]:
    """A new one that only this run uses (docs/SECURITY.md 3.1).

    The program has no option for another database, so that no real case can use one. So this run
    gets its own home folder while the database is opened.
    """
    before = os.environ.get("HOME")
    with ExitStack() as opened:
        os.environ["HOME"] = str(folder.absolute())
        try:
            database = opened.enter_context(open_database())
        finally:
            if before is None:
                del os.environ["HOME"]
            else:
                os.environ["HOME"] = before
        yield database


@dataclass
class Record:
    """What is known about one run. It is saved as `run.json`."""

    case: str
    kind: str
    version: Version
    repeat: int
    # `started` stays there if the scoring program was stopped, and then the reservation counts.
    state: Literal["started", "finished", "failed"]
    cost: int  # in millionths of a US dollar
    seconds: float
    failure: str | None = None  # why the scoring program itself could not finish this run
    requests: int = 0
    experiment_requests: int = 0  # those that are not part of a starting check
    ai_calls: int = 0
    calls_without_usage: int = 0  # their highest cost is in `cost`, and `tokens` has nothing
    refusals: int = 0  # replies that the provider itself refused to finish
    tokens: dict[str, int] = field(default_factory=dict)
    tools: dict[str, int] = field(default_factory=dict)  # how often the agent called each one
    end: str | None = None  # how the case ended
    stop_reason: str | None = None
    answer: dict[str, Any] | None = None
    reason: str | None = None  # in the words of the single prompt, not checked
    labels: list[list[Any]] = field(default_factory=list)  # each cause and its label
    used_the_search: bool | None = None
    score: dict[str, Any] | None = None
    cost_rule_was_wrong: bool = False
    cost_is_confirmed: bool = False  # by the owner, see `confirm_cost`

    @property
    def cost_is_known(self) -> bool:
        """Version 2 makes no AI calls. For the others, the provider must have counted each call."""
        is_counted = self.state == "finished" and not self.calls_without_usage
        return self.version == 2 or is_counted or self.cost_is_confirmed


def run_once(
    practice: PracticeCase,
    version: Version,
    repeat: int,
    model: Model | None,
    folder: Path,
    clock: Callable[[], float] = elapsed,
    **clocks: Callable,
) -> Record:
    """One complete run. If whodiffit itself fails, that is a result of the run too."""
    begin = clock()
    with prepared(practice, version, folder, clock=clock, **clocks) as run:
        started, database, case_id = run.started, run.database, run.started.case_id
        reason = None
        if version == 1:
            final, reason = single_prompt(run, model, practice.name)
            score = score_answer(practice, final)
            labels = []
        else:
            try:
                investigate(
                    started,
                    database,
                    show_nothing,
                    run.approval.answer,
                    model if version == 3 else None,
                )
            except ScoringFailed:
                raise
            except Exception:  # its report was saved, with the reason
                if not database.select("reports", case_id=case_id):
                    raise
            (report,) = database.select("reports", case_id=case_id)
            content = json.loads(report["content_json"].text)
            final = final_answer(content, has_agent=version == 3)
            score = score_findings(practice, content, final, has_agent=version == 3)
            labels = [[each["differences"], each["label"]] for each in content["causes"]]
        if run.approval.failure is not None:
            raise run.approval.failure
        if run.api.process.poll() is not None:
            raise ScoringFailed("The practice API stopped during the run.")
        (case,) = database.select("cases", id=case_id)
        requests, calls, cost = database.used(case_id)
        replies = [
            json.loads(row["content_json"].text)
            for row in database.select("steps", kind="reply")
            if row["content_json"] is not None
        ]
        kinds = {test["id"]: test["kind"] for test in database.select("tests")}
        record = Record(
            practice.name,
            practice.answer.kind,
            version,
            repeat,
            "finished",
            cost,
            0,  # known only when everything has stopped
            requests=requests,
            experiment_requests=sum(
                kinds.get(sent["test_id"], "start") != "start"
                for sent in database.select("requests")
            ),
            ai_calls=calls,
            calls_without_usage=calls - sum(bool(each.get("usage")) for each in replies),
            refusals=sum(each.get("stop", "").startswith("refusal") for each in replies),
            tokens=dict(sum((Counter(each.get("usage", {})) for each in replies), Counter())),
            tools=dict(Counter(call["tool"] for each in replies for call in each.get("calls", []))),
            end=case["state"],
            stop_reason=case["stop_reason"],
            answer={
                "diagnosis": as_list(final.diagnosis),
                "repair": as_list(final.repair),
                "is_firm": final.is_firm,
            },
            reason=reason,
            labels=labels,
            used_the_search=used_the_search(database) if version == 3 else None,
            score=score.as_json(),
            cost_rule_was_wrong=a_call_cost_too_much(database),
        )
    record.seconds = clock() - begin
    return record


def single_prompt(run: Prepared, model: Model, name: str) -> tuple[FinalAnswer, str | None]:
    """The same starting checks and the same permission as in version 3, and then one message."""
    runner = run.started.runner
    try:
        runner.check_start()
    except CaseStopped:
        return NO_ANSWER, None  # as in the other versions, this is a result of the run
    tools_with_consent(run.started, run.database, show_nothing, run.approval.answer, model)
    found = ask_single_prompt(run.started, run.database, model, name)
    runner.finish()
    return found


def check_before_scoring(practice: PracticeCase, model: Model, folder: Path) -> None:
    """Whether the case fits in one message. It sends no request and makes no AI call."""
    with prepared(practice, 1, folder) as run:
        results = {role: dict.fromkeys(("pass", "target failure", "unclear"), 10) for role in ROLES}
        check_it_fits(request_for(run.started, run.database, results), model, practice.name)


def used_the_search(database: Database) -> bool:
    """Whether the agent asked for the search, and it ran. Only then its result says so."""
    results = [
        json.loads(row["content_json"].text) for row in database.select("steps", kind="result")
    ]
    answers = [answer for each in results for answer in each.get("answers", [])]
    return any("search" in answer["result"] for answer in answers)


def a_call_cost_too_much(database: Database) -> bool:
    return any(
        json.loads(row["content_json"].text).get("problem") == COST_TOO_HIGH
        for row in database.select("steps", kind="reply")
        if row["content_json"] is not None
    )


def as_list(paths: frozenset[str] | None) -> list[str] | None:
    return None if paths is None else sorted(paths)


def show_nothing(text: Any) -> None:
    """Nobody watches a scoring run. Everything is saved."""

"""Version 1: one AI prompt with everything in it, and no tools (docs/TESTING.md section 7.1)."""

import json
import re
from collections import Counter
from collections.abc import Sequence
from importlib.resources import files
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evaluation.approval import ScoringFailed
from evaluation.practice_cases import Paths
from evaluation.run_score import FinalAnswer
from whodiffit.agent.loop import (
    COST_TOO_HIGH,
    LONGEST_CALL,
    PROVIDER_ERROR,
    Model,
    ProviderFailed,
    Reply,
    Request,
    TemporaryError,
    Told,
    last_check,
    wait_to_ask_again,
    whole,
)
from whodiffit.case import ROLES, read_evidence
from whodiffit.db import Database
from whodiffit.investigation import Started
from whodiffit.limits import LimitReached
from whodiffit.redact import Hidden
from whodiffit.report import content_of

PROMPT = "single-prompt-1.txt"  # a change is a new file, because each run saves this name
MOST_CALLS = 3  # one, and at most two more after a reply that cannot be used
NOT_IN_FORM = "The reply was not in the form that the prompt asks for."
NOT_COMPLETE = "The reply was not complete."
NO_ANSWER = FinalAnswer(None, None, is_firm=False)

type Results = dict[str, dict[str, int]]  # how often each setup gave which result at the start


class Given(BaseModel):
    """The form of the answer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    diagnosis: list[str]
    repair: list[str]
    certainty: Literal["firm", "suspected"]
    reason: Annotated[str, Field(min_length=1)]


def request_for(started: Started, database: Database, results: Results) -> Request:
    """Everything that version 3 can look up, complete and with its secrets hidden."""
    hider, case_id = started.access.hider, started.case_id
    (case,) = database.select("cases", id=case_id)
    content = json.loads(
        json.dumps(content_of(database, case_id), default=lambda hidden: hidden.text)
    )
    groups = {
        number: f"G{place}"
        for place, group in enumerate(content["groups"], start=1)
        for number in group
    }
    known = {
        "api": case["api"].text,
        "endpoint": case["endpoint"].text,
        "what_counts_as_the_failure": json.loads(case["rules_json"].text)["failure"],
        "results_when_checked_just_now": results,
        "setups": {
            row["role"]: json.loads(row["content_json"].text)
            for row in database.select("setups", case_id=case_id)
        },
        "differences": [
            {
                "id": f"D{each['number']}",
                "path": each["path"],
                "working": each["working"],
                "failing": each["failing"],
                "change_in_working": each["change_in_working"],
                "change_in_failing": each["change_in_failing"],
                "group": groups.get(each["number"]),
                "changes_on_every_run": each["changes_every_run"],
            }
            for each in content["differences"]
        ],
    }
    parts = [json.dumps(known, indent=1, ensure_ascii=False)]
    parts += [
        f"=== The file {hider.hide(name).text}\n{hider.hide_lines(text).text}"
        for name, text in read_evidence(started.case.folder)
    ]
    prompt = files("evaluation").joinpath(PROMPT).read_text("utf-8")
    return Request(prompt, (), (Told("\n\n".join(parts)),))


def results_of(started: Started, database: Database) -> Results:
    roles = {row: role for role, row in started.setup_ids.items()}
    counts = {role: Counter[Any]() for role in ROLES}
    for test in database.select("tests", case_id=started.case_id, kind="start"):
        for row in database.select("requests", test_id=test["id"]):
            counts[roles[test["setup_id"]]][row["result"]] += 1
    names = ("pass", "target failure", "unclear")
    return {role: {name: count[name] for name in names} for role, count in counts.items()}


def check_it_fits(request: Request, model: Model, name: str) -> int:
    """Nothing is ever cut to fit. Returns the highest cost of the call."""
    highest = model.highest(request)
    if highest is None:
        raise ScoringFailed("The highest cost of an AI call cannot be worked out for this model.")
    if highest.input_tokens + request.most_output > model.context:
        raise ScoringFailed(f"{name} does not fit in one message of this model. Make it smaller.")
    return highest.cost


def ask_single_prompt(
    started: Started, database: Database, model: Model, name: str
) -> tuple[FinalAnswer, str | None]:
    """The answer and its reason. The two setups were checked already."""
    request = request_for(started, database, results_of(started, database))
    paths = [each.path for each in started.differences]
    hider = started.access.hider
    for number in range(1, MOST_CALLS + 1):
        highest = check_it_fits(request, model, name)
        last_check(model, request, hider)
        try:
            row = started.limits.reserve_ai_call(highest, LONGEST_CALL)
        except LimitReached:
            break
        try:
            reply = model.reply(request, LONGEST_CALL)
        except (TemporaryError, ProviderFailed) as problem:
            save(database, row, {"problem": PROVIDER_ERROR, "status": problem.status})
            if isinstance(problem, ProviderFailed) or number == MOST_CALLS:
                break
            try:
                wait_to_ask_again(problem, number, started.limits, started.runner.wait)
            except LimitReached:
                break
            continue
        cost = highest if reply.cost is None else reply.cost
        if cost > highest:  # first, because the reply could have something that stops the case
            save(database, row, {"problem": COST_TOO_HIGH}, cost)
        given = answer_in(reply, len(paths))
        text = whole(hider.hide_ai(reply.text).text)
        content = {"text": text, "stop": reply.stop, "usage": reply.usage}
        if cost > highest:
            save(database, row, content | {"problem": COST_TOO_HIGH}, cost)
            break
        if given is None:
            problem = NOT_IN_FORM if reply.is_complete else NOT_COMPLETE
            save(database, row, content | {"problem": problem}, cost)
            continue
        save(database, row, content, cost)
        final = FinalAnswer(
            named(given.diagnosis, paths), named(given.repair, paths), given.certainty == "firm"
        )
        return final, whole(hider.hide_ai(given.reason).text)
    return NO_ANSWER, None


def answer_in(reply: Reply, differences: int) -> Given | None:
    """None if it is not complete, or not in the form that was asked for."""
    if not reply.is_complete or reply.calls:
        return None
    # Many models put JSON in a code block, whatever they are told. This is not a wrong answer.
    in_a_block = re.fullmatch(r"\s*```(?:json)?\s*\n(.*)\n\s*```\s*", reply.text, re.DOTALL)
    try:
        given = Given.model_validate_json(in_a_block[1] if in_a_block else reply.text)
    except ValidationError:
        return None
    known = {f"D{number}" for number in range(1, differences + 1)}
    return given if {*given.diagnosis, *given.repair} <= known else None


def named(ids: Sequence[str], paths: Sequence[str]) -> Paths:
    return frozenset(paths[int(each.removeprefix("D")) - 1] for each in ids)


def save(database: Database, row: int, content: dict[str, Any], cost: int | None = None) -> None:
    """Without a cost, the whole reservation counts as spent."""
    more = {} if cost is None else {"cost": cost}
    database.update("steps", row, content_json=Hidden(json.dumps(content)), **more)

"""Runs of the scoring program without waiting, and a player that stands in for the AI model."""

import json
import re
import time
from functools import partial
from pathlib import Path
from typing import Any

from scripted_model import COMPARE, SEARCH, ScriptedModel, asks, says, suggest
from scripted_model import test_of as prove

from evaluation.one_run import Record, Version, run_once
from evaluation.practice_cases import PracticeCase, load_practice_case, names_of
from whodiffit.agent.loop import Reply
from whodiffit.limits import elapsed

NAMES = names_of("development")


def case_named(number: int) -> PracticeCase:
    return load_practice_case("development", f"case-{number:03}")


class Clock:
    """Waiting takes no time, but whodiffit sees that it has passed."""

    waited = 0.0

    def sleep(self, seconds: float) -> None:
        self.waited += seconds

    def elapsed(self) -> float:
        return elapsed() + self.waited

    def now(self) -> float:
        return time.time() + self.waited


def quick() -> dict[str, Any]:
    clock = Clock()
    return {"clock": clock.elapsed, "now": clock.now, "sleep": clock.sleep}


def answer(diagnosis: list[str], repair: list[str], certainty: str = "suspected") -> str:
    given = {"diagnosis": diagnosis, "repair": repair, "certainty": certainty}
    return json.dumps(given | {"reason": "The log says so."})


class Player(ScriptedModel):
    """Plays both versions with AI. It knows the answers, and uses them only if `is_right` says so.

    As version 3, a wrong idea is to ask for the search at once.
    """

    def __init__(self, is_right: Any):
        super().__init__(context=200_000)
        self._is_right = is_right
        self.practice: PracticeCase | None = None
        self.script = self  # each reply is worked out when it is asked for

    def pop(self, _: int) -> Reply:
        request, right = self.requests[-1], self._is_right(self.practice)
        listed = self.practice.answer.causes
        cause = sorted(min(listed, key=lambda each: (len(each), sorted(each)))) if listed else []
        if "You answer once." in request.instructions:
            known = json.loads(request.messages[0].text.partition("\n\n=== ")[0])
            ids = {each["path"]: each["id"] for each in known["differences"]}
            repairs = self.practice.answer.repairs
            repair = sorted(min(repairs, key=len)) if repairs else []
            if not right:
                cause = repair = [next(path for path in ids if {path} not in [*listed, *repairs])]
            return says(answer([ids[each] for each in cause], [ids[each] for each in repair]))
        if not request.tools:
            return says("That is all.")
        step = len(request.messages) // 2
        if step == 0:
            return asks(COMPARE)
        if step == 1:
            if not right or not cause:
                return asks(SEARCH)
            ids = {each["path"]: each["id"] for each in self.was_told()[0]["items"] if "id" in each}
            return asks(suggest(*(ids[each] for each in cause)))
        if step == 2 and right and cause:
            return asks(prove(self.was_told()[0]["cause"]))
        return says("That is all.")

    def run(
        self, practice: PracticeCase, version: Version, repeat: int, model: Any, folder: Path
    ) -> Record:
        self.practice = practice
        return partial(run_once, **quick())(practice, version, repeat, model, folder)


def words_that_give_it_away(practice: PracticeCase) -> list[str]:
    """The answers, the names in the fault file, and how a fault is controlled."""
    text = practice.fault_file.read_text("utf-8")
    first_comment = text.splitlines()[0].partition(": ")[2]
    hidden = [name for name in practice.fault.differences if name.startswith("hidden.")]
    return [
        *("can_be_proven", "practice_api", "evaluation", "fault.toml", "matters", "expected = "),
        *re.findall(r'"((?:header|query|body|setting|hidden)\.[^"]+)"', text),
        *(name.partition(".")[2] for name in hidden),
        *(practice.answer.kind, first_comment, practice.name),
        *(practice.fault.customers.working.token, practice.fault.customers.failing.token),
        *(practice.fault.customers.working.id, practice.fault.customers.failing.id),
    ]

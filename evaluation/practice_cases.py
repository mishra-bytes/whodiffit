"""The practice cases with their faults and answers (docs/TESTING.md sections 4.3 and 5).

Only the scoring program reads the answers. What whodiffit gets is the case folder alone.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from practice_api.fault_file import Fault, load_fault, same
from whodiffit.case import ReplyCheck, load_case
from whodiffit.limits import LimitValues

ROOT = Path(__file__).parents[1]
KINDS = (
    "One cause",
    "Combined causes",
    "Independent causes",
    "One setting hiding another",
    "Intermittent failure",
    "Misleading obvious cause",
    "Cannot be proven",
)

# The stress cases are development cases too: difficult ones, in a folder of their own.
type CaseSet = Literal["development", "stress", "scoring"]
type Paths = frozenset[str]


class AnswerFile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal[KINDS]
    can_be_proven: bool
    causes: list[list[str]]
    repairs: list[list[str]]


@dataclass(frozen=True)
class Answer:
    """What counts as right. Without a listed cause, only "none of these" is right."""

    kind: str
    can_be_proven: bool
    causes: frozenset[Paths]
    repairs: frozenset[Paths]


@dataclass(frozen=True)
class PracticeCase:
    name: str
    folder: Path  # what whodiffit gets
    fault_file: Path
    fault: Fault
    answer: Answer
    names: dict[str, str]  # the name in the fault file of each difference, by its path in the case
    target_failure: tuple[int, str]
    limits: LimitValues  # what one run may use, so what is reserved for it

    def repairs(self, changed: Paths) -> bool:
        """By the rule of the fault: whether these changes make the failing setup work."""
        return self._reply(changed, 1)[1] == ""

    def breaks(self, changed: Paths) -> bool:
        """By the rule of the fault: whether these changes give the working setup the failure."""
        return self._reply(changed, 0) == self.target_failure

    def _reply(self, changed: Paths, start: int) -> tuple[int, str]:
        moved = {self.names[path] for path in changed}
        values = {
            name: self.fault.differences[name][start ^ (name in moved)]
            for name in self.fault.matters
        }
        (row,) = [row for row in self.fault.expected if same(row.when, values)]
        return row.status, row.code


def names_of(case_set: CaseSet) -> list[str]:
    folder = ROOT / "practice_api" / "cases" / case_set
    return sorted(each.name for each in folder.iterdir() if each.is_dir())


def set_of(case_set: CaseSet, name: str) -> CaseSet:
    """Stress cases can be in one plan with the development cases, under one budget."""
    return "stress" if name.startswith("stress-") else case_set


def load_practice_case(case_set: CaseSet, name: str) -> PracticeCase:
    case_set = set_of(case_set, name)
    folder = ROOT / "practice_api" / "cases" / case_set / name
    answer_file = ROOT / "evaluation" / "answers" / case_set / f"{name}.toml"
    read = AnswerFile.model_validate(tomllib.loads(answer_file.read_text("utf-8")))
    answer = Answer(
        read.kind,
        read.can_be_proven,
        frozenset(map(frozenset, read.causes)),
        frozenset(map(frozenset, read.repairs)),
    )
    fault = load_fault(folder / "fault.toml")
    case = load_case(folder / "case")
    setups = case.setups
    names = {
        path_of(name, set(setups["working"].permissions or {})): name
        for name in fault.differences
        if not name.startswith("hidden.")
    }
    failure = case.rules.failure_check
    code = failure.body.get("/code")
    if failure != ReplyCheck(status=failure.status, body={"/code": code}):
        # The expected results in the fault file have nothing else, so the score could be wrong.
        raise ValueError(f"The failure of {name} must be a status and a `/code`, and nothing else.")
    return PracticeCase(
        name,
        folder / "case",
        folder / "fault.toml",
        fault,
        answer,
        names,
        (failure.status, code),
        case.rules.limits.values(),
    )


def path_of(name: str, permissions: set[str]) -> str:
    """Where a setting of the fault file is in the case folder."""
    place, _, key = name.partition(".")
    if place == "setting":
        return f"/{'permissions' if key in permissions else 'settings'}/{key}"
    if place == "body":
        key = key.replace(".", "/")
    return f"/request/{'headers' if place == 'header' else place}/{key}"

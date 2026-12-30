"""Runs all cases with all versions, within the money and time that the owner has set.

The order is in docs/TESTING.md section 7.4: every case and version finishes its first repeat before
the second one starts. Before a run starts, its highest cost and longest time are saved as used. If
they do not fit any more, nothing new starts. A run that has started is never interrupted.
"""

import fcntl
import hashlib
import json
import os
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from evaluation.approval import ScoringFailed
from evaluation.one_run import (
    Record,
    Version,
    a_call_cost_too_much,
    check_before_scoring,
    own_database,
    run_once,
)
from evaluation.practice_cases import ROOT, CaseSet, PracticeCase, load_practice_case, set_of
from evaluation.single_prompt import PROMPT
from whodiffit.agent.loop import INSTRUCTIONS, Model

SPARE_SECONDS = 60  # for starting the practice API and for the report of a run
MOST_ATTEMPTS = 2  # a run is repeated only if the scoring program itself failed
RECORD = "run.json"
SETTINGS = "settings.json"


@dataclass(frozen=True)
class Budget:
    """What the owner allowed for all runs together. There is no default."""

    cost: int  # in millionths of a US dollar
    seconds: float


@dataclass(frozen=True)
class Plan:
    case_set: CaseSet
    cases: tuple[str, ...]
    versions: tuple[Version, ...]
    repeats: int
    budget: Budget

    def slots(self) -> list[tuple[int, str, Version]]:
        return [
            (repeat, case, version)
            for repeat in range(1, self.repeats + 1)
            for case in self.cases
            for version in self.versions
        ]


def run_all(
    plan: Plan, model: Model | None, results: Path, run: Callable[..., Record] = run_once
) -> str | None:
    """Every run that is still missing in `results`. Returns why it ended early, or None."""
    with only_one(results):
        return run_missing(plan, model, results, run)


@contextmanager
def only_one(results: Path) -> Iterator[None]:
    """Two scoring programs at the same time could both do the same run, and count it twice."""
    results.mkdir(parents=True, exist_ok=True)
    folder = os.open(results, os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError:
        raise ScoringFailed("Another scoring program uses this folder for its results.") from None
    finally:
        os.close(folder)


def run_missing(
    plan: Plan, model: Model | None, results: Path, run: Callable[..., Record]
) -> str | None:
    practice = {name: load_practice_case(plan.case_set, name) for name in plan.cases}
    if model is None and plan.versions != (2,):
        raise ScoringFailed("Versions 1 and 3 need an AI model.")
    if 1 in plan.versions:
        with TemporaryDirectory() as folder:
            for name, each in practice.items():
                check_before_scoring(each, model, new_folder(Path(folder), name))
    freeze(plan, model, results)  # only now, so that a case with a mistake can still be corrected
    for repeat, name, version in plan.slots():
        while not is_finished(results, repeat, name, version):
            freeze(plan, model, results)  # again, because the runs together can take days
            reason = run_next(plan, practice[name], version, repeat, model, results, run)
            if reason is not None:
                return reason
    return None


def run_next(
    plan: Plan,
    practice: PracticeCase,
    version: Version,
    repeat: int,
    model: Model | None,
    results: Path,
    run: Callable[..., Record],
) -> str | None:
    """One attempt of one run. Returns why no more runs may start, or None."""
    done = records_in(results)
    if any(each.cost_rule_was_wrong for each in done):
        return "An AI call cost more than its highest cost, so the rule for this model is wrong."
    if unknown := [name for name, each in named_records_in(results) if not each.cost_is_known]:
        return (
            f"The final cost of {', '.join(unknown)} is not known. No other run starts until the "
            "owner has looked it up at the provider and confirmed it with `python -m evaluation "
            "confirm-cost`."
        )
    slot = (repeat, practice.name, version)
    before = [each for each in done if (each.repeat, each.case, each.version) == slot]
    if len(before) >= MOST_ATTEMPTS:
        return f"The scoring program failed {MOST_ATTEMPTS} times at the same run."
    cost = 0 if version == 2 else practice.limits.ai_cost
    seconds = practice.limits.seconds + SPARE_SECONDS
    if sum(each.cost for each in done) + cost > plan.budget.cost:
        return "The money that is left is not enough for the next run."
    if sum(each.seconds for each in done) + seconds > plan.budget.seconds:
        return "The time that is left is not enough for the next run."
    name, number = f"{repeat}-{practice.name}-version-{version}", len(before) + 1
    while (results / "runs" / f"{name}-{number}").exists():
        number += 1  # the program was stopped before this attempt was saved, so nothing ran
    folder = new_folder(results / "runs", f"{name}-{number}")
    record = Record(
        practice.name, practice.answer.kind, version, repeat, "started", cost, seconds
    )  # so if the scoring program is stopped now, all of it counts as used
    save(folder, record)
    try:
        record = run(practice, version, repeat, model, folder)
    except Exception as problem:
        # What it really used is not known.
        record.state, record.failure = "failed", f"{type(problem).__name__}: {problem}"
    save(folder, record)
    return None


def confirm_cost(results: Path, name: str, cost: int) -> None:
    """The owner looked up what a run cost, in millionths of a US dollar. `name` is its folder."""
    with only_one(results):
        record = dict(named_records_in(results)).get(name)
        if record is None or record.cost_is_known:
            raise ScoringFailed(f"No run with the name {name} waits for its cost.")
        folder = results / "runs" / name
        # What the run saved can show a wrong rule, also if the run could not say so any more.
        if (folder / ".whodiffit").exists():
            with own_database(folder) as database:
                record.cost_rule_was_wrong |= a_call_cost_too_much(database)
        record.cost_rule_was_wrong |= cost > record.cost  # which was the most it could cost
        record.cost, record.cost_is_confirmed = cost, True
        save(folder, record)


def named_records_in(results: Path) -> list[tuple[str, Record]]:
    files = sorted((results / "runs").glob(f"*/{RECORD}"))
    return [(file.parent.name, Record(**json.loads(file.read_text("utf-8")))) for file in files]


def records_in(results: Path) -> list[Record]:
    return [record for _, record in named_records_in(results)]


def is_finished(results: Path, repeat: int, name: str, version: Version) -> bool:
    return any(
        (each.repeat, each.case, each.version, each.state) == (repeat, name, version, "finished")
        for each in records_in(results)
    )


def save(folder: Path, record: Record) -> None:
    write(folder / RECORD, asdict(record))


def write(file: Path, content: dict[str, Any]) -> None:
    """Complete or not at all, also if the program is stopped here."""
    new = file.with_suffix(".new")
    new.write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n", "utf-8")
    new.replace(file)


def new_folder(parent: Path, name: str) -> Path:
    folder = parent / name
    folder.mkdir(parents=True)  # an error if it exists, because every run starts fresh
    return folder


# --- What may not change once the first run has started (docs/TESTING.md section 5)


def freeze(plan: Plan, model: Model | None, results: Path) -> None:
    """Save the settings at the first start. Later runs in this folder need exactly the same."""
    settings = json.loads(json.dumps(settings_of(plan, model)))
    file = results / SETTINGS
    if not file.exists():
        if any(results.iterdir()):
            raise ScoringFailed("The folder for the results is not empty.")
        write(file, settings)
        return
    refuse_changes(settings, results)


def check_settings(plan: Plan, results: Path) -> None:
    """The same before a report. Then the model may not be known, because no key was asked for."""
    settings = json.loads(json.dumps(settings_of(plan, None)))
    refuse_changes({name: settings[name] for name in settings if name != "model"}, results)


def refuse_changes(settings: dict[str, Any], results: Path) -> None:
    saved = json.loads((results / SETTINGS).read_text("utf-8"))
    changed = sorted(name for name in settings if settings[name] != saved.get(name))
    if changed:
        raise ScoringFailed(f"This changed after the first run started: {', '.join(changed)}.")


def settings_of(plan: Plan, model: Model | None) -> dict[str, Any]:
    ai = None if model is None else [model.provider, model.name, model.settings, model.context]
    return asdict(plan) | {
        "model": ai,
        "instructions": INSTRUCTIONS,
        "prompt": PROMPT,
        "files": fingerprint(files_used(*{set_of(plan.case_set, each) for each in plan.cases})),
    }


def files_used(*case_sets: CaseSet) -> list[Path]:
    """The program, the scoring rules, and the cases of these sets. Never those of another set."""
    folders: Sequence[tuple[str, str]] = (
        ("whodiffit", "**/*"),
        ("practice_api", "*"),
        ("evaluation", "*"),
        *((f"practice_api/cases/{each}", "**/*") for each in case_sets),
        *((f"evaluation/answers/{each}", "*") for each in case_sets),
    )
    found = [file for folder, pattern in folders for file in (ROOT / folder).glob(pattern)]
    found += [ROOT / "uv.lock"]
    return sorted(
        file
        for file in found
        if file.is_file() and "__pycache__" not in file.parts and file.name != ".DS_Store"
    )


def fingerprint(files: list[Path]) -> str:
    total = hashlib.sha256()
    for file in files:
        content = hashlib.sha256(file.read_bytes()).hexdigest()
        total.update(f"{file.relative_to(ROOT)} {content}\n".encode())
    return total.hexdigest()

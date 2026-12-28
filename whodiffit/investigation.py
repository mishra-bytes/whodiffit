"""Runs the steps in docs/ARCHITECTURE.md section 4. The caller holds the lock."""

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from whodiffit.case import ROLES, Case, Role
from whodiffit.compare import MISSING, Difference, Found, compare_setups, names_in
from whodiffit.db import Database
from whodiffit.limits import Limits, elapsed
from whodiffit.redact import Hidden, Hider
from whodiffit.report import save_report
from whodiffit.runner.changes import AskText, Changes, nobody
from whodiffit.runner.checks import check_last_responses
from whodiffit.runner.guard import (
    Access,
    Approvals,
    Ask,
    approve_targets,
    fingerprint,
    open_access,
    plan_of,
    refuse_blocked,
)
from whodiffit.runner.http import Lookup, Sender, look_up
from whodiffit.runner.repeats import RULES
from whodiffit.runner.runner import CaseStopped, Runner, reason_of
from whodiffit.runner.search import Search, in_priority


@dataclass
class Started:
    """A case that was approved and saved. Its first request can now be sent."""

    case: Case
    case_id: int
    differences: list[Difference]
    plans: dict[Role, dict[str, Any]]
    setup_ids: dict[Role, int]
    difference_ids: dict[str, int]
    access: Access
    approvals: Approvals
    limits: Limits
    sender: Sender
    changes: Changes
    runner: Runner


def start_case(
    case: Case,
    database: Database,
    environment: Mapping[str, str],
    ask: Ask,
    ask_text: AskText = nobody,
    mode: Literal["ai", "no-ai"] = "no-ai",
    lookup: Lookup = look_up,
    clock: Callable[[], float] = elapsed,
    now: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
) -> Started:
    """Everything before the first request. It stops if a target is blocked or the user says no."""
    differences = compare_setups(case)

    def current_plan(role: Role) -> dict[str, Any]:
        return plan_of(case, differences, role)

    plans = {role: current_plan(role) for role in ROLES}
    refuse_blocked(database, plans.values())

    # If the user says no, this row and the answer are all that is saved.
    case_id = database.insert("cases", state="refused", mode=mode, started_at=now())
    approvals = Approvals(database, case_id, ask)
    access = open_access(case, database, approvals, environment)
    check_last_responses(case, access.hider)
    approve_targets(plans, access, approvals)

    setup_ids, difference_ids = save_case(database, case_id, case, plans, differences, access.hider)
    limits = Limits(database, case_id, case.rules.limits.values(), clock)
    timeout = case.rules.request_timeout_seconds
    sender = Sender(approvals, current_plan, access, database, limits, timeout, lookup)
    changes = Changes(
        case,
        plans,
        setup_ids,
        difference_ids,
        sender,
        database,
        limits,
        access,
        ask,
        ask_text,
        clock,
        now,
        sleep,
    )
    runner = Runner(
        case,
        case_id,
        differences,
        plans,
        setup_ids,
        difference_ids,
        access,
        approvals,
        limits,
        sender,
        changes,
        database,
        now,
        sleep,
    )
    return Started(
        case,
        case_id,
        differences,
        plans,
        setup_ids,
        difference_ids,
        access,
        approvals,
        limits,
        sender,
        changes,
        runner,
    )


def save_case(
    database: Database,
    case_id: int,
    case: Case,
    plans: dict[Role, dict[str, Any]],
    differences: list[Difference],
    hider: Hider,
) -> tuple[dict[Role, int], dict[str, int]]:
    """Save what is tested, with its secrets hidden. Returns the rows of setups and differences."""

    def saved(path: str, value: Found) -> Hidden | None:
        return None if value is MISSING else hider.hide_json(value, names_in(path))

    rules = case.rules
    saved_rules = json.loads(rules.model_dump_json(by_alias=True)) | {"repeat_rules": RULES}
    with database.transaction():
        database.update(
            "cases",
            case_id,
            state="running",
            name=hider.hide(rules.name),
            api=hider.hide(rules.api),
            endpoint=hider.hide(rules.endpoint),
            failure_status=rules.failure_check.status,
            rules_json=hider.hide_json(saved_rules),
        )
        setup_ids = {
            role: database.insert(
                "setups",
                case_id=case_id,
                role=role,
                target=json.dumps(fingerprint(database.key, plans[role])),
                content_json=hider.hide_json(case.setups[role].model_dump(exclude_unset=True)),
            )
            for role in ROLES
        }
        difference_ids = {
            each.path: database.insert(
                "differences",
                case_id=case_id,
                path=hider.hide(each.path),
                working_value=saved(each.path, each.working),
                failing_value=saved(each.path, each.failing),
                change_type_in_working=each.type_in_working,
                change_type_in_failing=each.type_in_failing,
                changes_every_run=int(each.changes_every_run),
            )
            for each in differences
        }
    return setup_ids, difference_ids


def investigate(started: Started, database: Database, show: Callable[[str], None]) -> None:
    """Everything from the first request to the saved report, without AI."""
    case_id, runner = started.case_id, started.runner
    show(f"This is case {case_id}. First, both setups must give their expected results.")
    try:
        runner.check_start()
        show("They do. Now whodiffit searches for the cause. This can take a while.")
        found = Search(runner, database, in_priority(started.case, runner.units)).run()
        if found.stopped is None:
            database.update("cases", case_id, state="finished", finished_at=time.time())
    except CaseStopped:
        pass  # the runner saved why
    except BaseException as problem:  # such as Ctrl-C. Everything was undone, or it is blocked.
        reason = reason_of(problem)
        database.update(
            "cases", case_id, state="stopped", stop_reason=reason, finished_at=time.time()
        )
        save_report(database, case_id)
        raise
    save_report(database, case_id)

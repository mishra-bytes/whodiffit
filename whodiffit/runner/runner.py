"""Runs tests: the starting checks, and repair and break tests (docs/TEST_ENGINE.md section 5).

It saves what happened. It never decides about a label, which only `proof.py` does.
"""

import time
from collections.abc import Callable, Collection, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Literal

from whodiffit.case import ROLES, Case, Role
from whodiffit.compare import Difference, Unit, make_units
from whodiffit.db import Database
from whodiffit.limits import LimitReached, Limits
from whodiffit.redact import Hidden, Known, SecretFound, UnsafeValue
from whodiffit.runner.changes import (
    Changes,
    NotAsExpected,
    definition_of,
    is_checked_again,
    reserve_for,
    reserve_for_all,
)
from whodiffit.runner.checks import (
    HiddenReply,
    Result,
    asked_wait,
    classify,
    hide_check,
    is_rate_limit,
)
from whodiffit.runner.guard import (
    Access,
    Approvals,
    AskSecret,
    Blocked,
    Declined,
    Planned,
    Refused,
    approve_test,
    holds,
    is_sendable,
    no_secret,
)
from whodiffit.runner.http import Sender
from whodiffit.runner.proof import (
    HOPED,
    SETUP_OF,
    UNCHANGED,
    Kind,
    Label,
    set_label,
    testable_kinds,
)
from whodiffit.runner.repeats import RULES, settled

PROOF_READINGS = ("unchanged", "test", "unchanged")  # before, during and after a change
MOST_WAITS = 3  # for each condition, if the API limits the rate

DRIFT = "The unchanged {role} setup no longer gives its expected result, so the case stopped."
BLOCKED = (
    "A change is not confirmed as undone, so its target is blocked and the case stopped. "
    "Run `whodiffit restore {case_id}` to see what to put back."
)
THROWN_OUT = "Thrown out, because an unchanged setup did not keep its expected result."
DECLINED = "The user did not approve it."
UNSAFE = "A reply could not be hidden safely, so the case stopped."


@dataclass(frozen=True)
class Proof:
    """What a full proof of a cause takes, before it starts."""

    kinds: dict[Kind, str]  # each possible direction, and what the user must do in its tests
    fewest_requests: int
    most_requests: int


class CaseStopped(Exception):
    """No more tests can run in this case. The message is safe to show and to save."""


class NotValid(Exception):
    """This test shows nothing. The case can go on."""


class Runner:
    """Runs the tests of one case, one at a time."""

    def __init__(
        self,
        case: Case,
        case_id: int,
        differences: list[Difference],
        plans: dict[Role, dict[str, Any]],
        setup_ids: dict[Role, int],
        difference_ids: dict[str, int],
        access: Access,
        approvals: Approvals,
        limits: Limits,
        sender: Sender,
        changes: Changes,
        database: Database,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        ask_secret: AskSecret = no_secret,
    ):
        self.units = make_units(differences, case.rules.groups)
        self._case = case
        self._case_id = case_id
        self._plans = plans
        self._setup_ids = setup_ids
        self._difference_ids = difference_ids
        self._access = access
        self._approvals = approvals
        self._limits = limits
        self._sender = sender
        self._changes = changes
        self._database = database
        self._now = now
        self._sleep = sleep
        self._ask_secret = ask_secret
        # An earlier credential may hold other settings, so none is taken as a new one.
        self._earlier_credentials = set(access.credentials.values())
        checks = case.rules.pass_check, case.rules.failure_check
        self._checks = [hide_check(check, access.hider) for check in checks]
        disposable = case.rules.disposable
        self._reset = None if disposable is None else disposable.reset
        self._units_of: dict[int, list[Unit]] = {}  # by cause
        self._change_sets: dict[frozenset[str], int] = {}  # by the paths of their differences
        self._searched: dict[tuple[Kind, frozenset[str]], Result | None] = {}
        self.ended: str | None = None  # why no test can run any more
        self.limit_reached = False  # whether that is because of a limit

    # --- What the search and the agent call

    def check_start(self) -> None:
        """Both unchanged setups must give their expected results, or the case stops."""
        for unit in self.units:
            if len(unit.differences) > 1:
                self._change_set([unit])  # so that the report knows every confirmed group
        if {role: self._start(role) for role in ROLES} != UNCHANGED:
            self.stop("The two setups did not give their expected results at the start.")

    def add_cause(
        self,
        units: list[Unit],
        suggested_by: Literal["agent", "search"],
        reason: Hidden | None = None,
        suggested_fix: Hidden | None = None,
    ) -> int:
        """Save a suspected cause. The same set of changes is always the same cause."""
        for cause_id, known in self._units_of.items():
            if paths_of(known) == paths_of(units):
                return cause_id
        self._refuse_if_ended()
        cause_id = self._database.insert(
            "causes",
            case_id=self._case_id,
            change_set_id=self._change_set(units, is_suggested=suggested_by == "agent"),
            suggested_by=suggested_by,
            reason=reason,
            suggested_fix=suggested_fix,
        )
        self._units_of[cause_id] = units
        return cause_id

    def causes(self) -> dict[int, list[Unit]]:
        """The units of every cause so far, the first one first."""
        return dict(self._units_of)

    def tests_by_set(self) -> dict[frozenset[str], list[dict[str, Any]]]:
        """The saved tests of every set of changes so far, by the paths of its differences."""
        return {
            paths: self._database.select("tests", change_set_id=row)
            for paths, row in self._change_sets.items()
        }

    def what_a_proof_takes(self, cause_id: int) -> Proof:
        (cause,) = self._database.select("causes", id=cause_id)
        kinds, fewest, most = {}, 0, 0
        for kind in testable_kinds(self._database, cause["change_set_id"]):
            role = SETUP_OF[kind]
            plan = self._plans[role]
            paths = paths_of(self._units_of[cause_id])
            changed = [path for path in paths if path not in plan["swaps"]]
            by_hand = [path for path in changed if path in plan["manual"]]
            actions = {
                "approve": self._must_ask(role, changed),
                "change something by hand": by_hand,
                "type a new credential": any(path in plan["new_ones"] for path in changed),
            }
            needed = [action for action, is_needed in actions.items() if is_needed]
            kinds[kind] = " and ".join(needed) or "nothing"
            fewest += self._fewest_requests(kind, changed, len(by_hand))
            most += self._most_requests(role, changed, PROOF_READINGS)
        # With only one direction, there is no second round.
        rounds = RULES["rounds"] if len(kinds) == len(HOPED) else 1
        return Proof(kinds, rounds * fewest, rounds * most)

    def finish(self, reason: str = "The investigation has ended.") -> None:
        """The case ends as planned. No test can run after this."""
        self._refuse_if_ended()
        self._label_the_rest()
        self._database.update("cases", self._case_id, state="finished", finished_at=self._now())
        self.ended = reason

    def stop(self, reason: str, limit_reached: bool = False) -> None:
        """End the case. The labels that are complete stay as they are."""
        self.ended, self.limit_reached = reason, limit_reached
        if reason in [DRIFT.format(role=role) for role in ROLES]:
            found = self._database.select("tests", case_id=self._case_id, kind="search", valid=1)
            for test in found:
                self._database.update("tests", test["id"], valid=0, invalid_reason=THROWN_OUT)
        self._label_the_rest()
        self._database.update(
            "cases", self._case_id, state="stopped", stop_reason=reason, finished_at=self._now()
        )
        raise CaseStopped(reason)

    def give_up(self, problem: BaseException) -> None:
        """The case ends because of an error, or because the user stopped the program.

        If this came while the case was ending, the rest of that is done now.
        """
        self.ended = self.ended or reason_of(problem)
        (case,) = self._database.select("cases", id=self._case_id)
        if case["state"] == "running":
            with suppress(CaseStopped):
                self.stop(self.ended)

    def prove(self, cause_id: int) -> Label:
        """Test a cause in both directions, twice if round 1 works. A label is never repeated."""
        (cause,) = self._database.select("causes", id=cause_id)
        if cause["label"] is not None:
            return cause["label"]
        self._refuse_if_ended()
        try:
            self._prove(cause_id, testable_kinds(self._database, cause["change_set_id"]))
        finally:  # also if the case stops here, or the user stops the program
            label = set_label(self._database, cause_id)
        return label

    def search_test(self, kind: Kind, units: list[Unit]) -> Result | None:
        """Section 7: one direction, without the checks of the unchanged setup. It proves nothing.

        None if it did not finish, such as when the user said no. The same test never runs twice,
        and the user is not asked again for a cause that they declined.
        """
        key = kind, frozenset(paths_of(units))
        if key in self._searched:
            return self._searched[key]
        if self.is_declined(units):
            return None
        self._refuse_if_ended()
        if self._limits.requests_left() < self._proof_cost(units[:2]):
            self.stop(
                "There are not enough requests left to prove what the search could find.",
                limit_reached=True,
            )
        role = SETUP_OF[kind]
        paths = in_order(units, self._plans[role]["manual"])
        test_id = self._new_test("search", role, change_set_id=self._change_set(units))

        def steps() -> Result:
            self._prepare(test_id, role, paths, ["search"])
            return self._with_changes(test_id, role, paths, "search")

        result = self._searched[key] = self._run(test_id, steps)
        if result is not None:
            self._finish(test_id, result)
        return result

    def is_declined(self, units: list[Unit]) -> bool:
        """Whether the user said no to a proof of exactly this set. It says nothing of its parts."""
        paths = frozenset(paths_of(units))
        if paths not in self._change_sets:
            return False
        tests = self._database.select(
            "tests", change_set_id=self._change_sets[paths], invalid_reason=DECLINED
        )
        return any(test["cause_id"] is not None for test in tests)

    def _proof_cost(self, units: list[Unit]) -> int:
        """An estimate of the most requests that a full proof of these units takes."""
        readings = 2 * RULES["unchanged"]["most"] + RULES["test"]["most"]
        # With an item: create it, find it, remove it, and look again.
        each = 4 if self._case.rules.created_item is not None else 1
        each += self._reset is not None
        changed = [
            path
            for role in ROLES
            for path in paths_of(units)
            if path not in self._plans[role]["swaps"]
        ]
        # Read, change, confirm, undo and confirm, for each changed setting.
        most = RULES["rounds"] * (len(ROLES) * readings * each + 5 * len(changed))
        # The whole undo reserve must still fit in the last test. Undoing usually takes 2 requests
        # for each change. The readings after it can use what is left.
        held = 0
        for role in ROLES:
            paths = [path for path in paths_of(units) if path in self._plans[role]["values"]]
            items = [None] if self._case.rules.created_item is not None else []
            needs = [definition_of(self._case, role, path) for path in [*paths, *items]]
            held = max(held, reserve_for_all(needs)[0] - 2 * len(needs))
        return most + max(0, held - RULES["unchanged"]["most"] * each)

    # --- One test

    def _prove(self, cause_id: int, kinds: list[Kind]) -> None:
        for number in range(1, RULES["rounds"] + 1):
            results = {}
            for kind in kinds:
                results[kind] = self._proof_test(cause_id, kind, number)
                if results[kind] is None:  # the cause can only be Unconfirmed now
                    return
            if results != HOPED:
                return

    def _proof_test(self, cause_id: int, kind: Kind, number: int) -> Result | None:
        """One repair or break test. None if it did not finish."""
        role = SETUP_OF[kind]
        paths = in_order(self._units_of[cause_id], self._plans[role]["manual"])
        test_id = self._new_test(kind, role, cause_id=cause_id, round=number)

        def steps() -> tuple[Result, Result]:
            self._prepare(test_id, role, paths, PROOF_READINGS)
            if self._take(test_id, role, "before", "unchanged") != UNCHANGED[role]:
                raise CaseStopped(DRIFT.format(role=role))
            result = self._with_changes(test_id, role, paths, "test")
            return result, self._take(test_id, role, "after", "unchanged")

        both = self._run(test_id, steps)
        if both is None:
            return None
        result, after = both
        drift = None if after == UNCHANGED[role] else DRIFT.format(role=role)
        self._finish(test_id, result, drift)
        if drift:
            self.stop(drift)
        return result

    def _start(self, role: Role) -> Result:
        test_id = self._new_test("start", role)

        def steps() -> Result:
            self._prepare(test_id, role, [], ["start"])
            return self._take(test_id, role, "test", "start")

        result = self._run(test_id, steps)
        if result is None:
            (test,) = self._database.select("tests", id=test_id)
            self.stop(f"The {role} setup could not be checked. {test['invalid_reason']}")
        self._finish(test_id, result)
        return result

    def _run[T](self, test_id: int, steps: Callable[[], T]) -> T | None:
        """Whatever goes wrong, undo first. Then save it, and stop the case if it must not go on."""
        self._refuse_if_ended()
        try:
            return steps()
        except BaseException as problem:
            is_undone = self._changes.undo_all()
            if self._changes.is_unsafe and isinstance(problem, Exception):
                problem = CaseStopped(UNSAFE)
            self._database.update(
                "tests", test_id, state="unfinished", valid=0, invalid_reason=reason_of(problem)
            )
            if not isinstance(problem, Exception):  # such as Ctrl-C
                raise
            is_limit = isinstance(problem, LimitReached)
            if not is_undone:
                self.stop(BLOCKED.format(case_id=self._case_id), is_limit)
            if isinstance(problem, Blocked | CaseStopped | LimitReached | SecretFound):
                self.stop(reason_of(problem), is_limit)
            if isinstance(problem, Declined | NotAsExpected | NotValid | Refused):
                return None
            raise

    def _prepare(self, test_id: int, role: Role, paths: list[str], rules: Sequence[str]) -> None:
        """Hold back what undoing needs, and ask the user if the test can change data."""
        plan = self._plans[role]
        swapped = frozenset(paths) & plan["swaps"].keys()
        changed = [path for path in paths if path not in swapped]
        self._changes.hold(role, changed)
        if not self._must_ask(role, changed):
            return
        requests = [Planned(role)]
        if swapped:
            requests.append(Planned(role, swapped=swapped))
        if plan["item"] is not None:
            names = ("find item", "remove item", "status item")
            requests += [Planned(role, name) for name in names if name in plan["templates"]]
        if self._reset is not None:
            requests.append(Planned(role, "reset"))
        for path in changed:
            names = [f"{step} {path}" for step in ("check", "apply", "undo", "status")]
            requests += [Planned(role, name) for name in names if name in plan["templates"]]
        most = self._most_requests(role, changed, rules)
        approve_test(plan, self._access, self._approvals, test_id, requests, most)

    def _must_ask(self, role: Role, changed: list[str]) -> bool:
        """Whether a test can change data, so that the user must approve it."""
        plan = self._plans[role]
        return bool(changed) or plan["item"] is not None or plan["disposable"] is not None

    def _fewest_requests(self, kind: Kind, changed: list[str], by_hand: int) -> int:
        """What one proof test sends if everything works the first time."""
        role = SETUP_OF[kind]
        has_reset = self._reset is not None
        extra, item = {}, self._case.rules.created_item
        if item is not None:
            # Find it, remove it and look again. After a failure, look twice, and ask in between.
            extra = {"pass": 3, "target failure": 2 + (item.status_check is not None)}
        results = {"unchanged": UNCHANGED[role], "test": HOPED[kind]}
        fewest = sum(
            RULES[rule]["lead"] * (1 + has_reset + extra.get(results[rule], 0))
            for rule in PROOF_READINGS
        )
        # Read, change, confirm, undo and confirm. The user makes a manual change.
        fewest += 5 * len(changed) - 2 * by_hand
        # Look once more after the resets, and once more at the whole set.
        definitions = [definition_of(self._case, role, path) for path in changed]
        return fewest + (has_reset + is_checked_again(definitions)) * len(changed)

    def _most_requests(self, role: Role, changed: list[str], rules: Sequence[str]) -> int:
        """Every request that one test can send."""
        # Every reading, and trying again when the API limits the rate.
        most = sum(RULES[rule]["most"] + MOST_WAITS for rule in rules)
        if self._plans[role]["item"] is not None:
            most += most * reserve_for(definition_of(self._case, role, None))[0]
        if self._reset is not None:
            most += most + len(changed)
        definitions = [definition_of(self._case, role, path) for path in changed]
        most += sum(2 + definition.most_checks for definition in definitions)
        return most + reserve_for_all(definitions)[0]

    def _with_changes(self, test_id: int, role: Role, paths: list[str], rule: str) -> Result:
        """Make the changes, take the readings, and undo the changes."""
        swapped = frozenset(paths) & self._plans[role]["swaps"].keys()
        for path in paths:
            if path not in swapped and not self._changes.make(test_id, role, path):
                raise NotValid("A change could not be confirmed.")
        try:
            if any(path in self._plans[role]["new_ones"] for path in paths):
                self._sender.new_credential = self._new_credential(role)
            result = self._take(test_id, role, "test", rule, swapped)
        finally:
            self._sender.new_credential = None
        seen = "changed" if self._reset is None else self._changes.look_again()
        if seen == "original":
            raise NotValid("The reset also put back a setting that was changed for the test.")
        if seen == "unclear":
            raise NotValid("A check could not show that a changed setting was still in place.")
        if not self._changes.undo_all():
            raise CaseStopped(BLOCKED.format(case_id=self._case_id))
        return result

    def _new_credential(self, role: Role) -> str:
        """Ask for one that was made after the change, but not for longer than a test may take."""
        typed = self._ask_secret(
            f"The {role} setup is changed now. Make a new credential for it at the provider, and "
            "type it here. Do not end the first one, because it is still needed to put the "
            "setting back. Leave this empty to skip the test.",
            self._limits.seconds_left(),
        )
        user_name = self._case.rules.targets[role].credential.user_name
        try:
            is_new = typed not in self._earlier_credentials
            if is_sendable(typed) and is_new and not holds(self._access.kept_apart, typed):
                self._earlier_credentials.add(typed)
                self._access.hider.add(Known(typed, is_credential=True, user_name=user_name))
                return typed
        except UnsafeValue:
            pass  # such as one that is too short
        raise NotValid("No new credential was given, or it was not new or cannot be used safely.")

    # --- Readings

    def _take(
        self,
        test_id: int,
        role: Role,
        purpose: Literal["before", "test", "after"],
        rule: str,
        swapped: frozenset[str] = frozenset(),
    ) -> Result:
        """Repeat the tested request until its result settles."""
        readings: list[Result] = []
        waits = 0
        while (result := settled(readings, RULES[rule])) is None:
            if self._reset is not None:
                self._start_again(test_id, role)
            sent = self._changes.send_tested(
                Planned(role, swapped=swapped),
                test_id,
                purpose=purpose,
                repeat_number=len(readings) + 1,
            )
            if self._changes.is_unsafe:
                raise CaseStopped(UNSAFE)
            if sent is None:
                raise NotValid(
                    "An item that the tested request may have created could not be settled, or the "
                    "changes had to be undone before you were asked about it."
                )
            if self._reset is not None and not sent.reply.is_success():
                self.wait(self._reset.longest_effect_seconds)  # it may still do something
            reading = classify(sent.reply, *self._checks)
            if is_rate_limit(sent.reply, *self._checks):
                if waits == MOST_WAITS:
                    raise CaseStopped("The API still limited the rate after three waits.")
                waits += 1
                if not self._changes.has_waited:
                    self._wait_as_asked(sent.reply)
                continue  # this was not a reading
            self._database.update("requests", sent.request_id, result=reading)
            readings.append(reading)
        return result

    def _start_again(self, test_id: int, role: Role) -> None:
        """Remove what earlier readings left behind in a disposable environment."""
        sent = self._sender.send(
            Planned(role, "reset"),
            timeout=self._reset.timeout_seconds,
            test_id=test_id,
            purpose="cleanup",
        )
        if not sent.reply.is_success():
            raise CaseStopped("A reset did not work, so readings could not start the same way.")
        self.wait(self._reset.wait_seconds)

    def wait(self, seconds: float) -> None:
        self._limits.check_time(seconds)  # without the time held back for undoing
        self._sleep(seconds)

    def _wait_as_asked(self, reply: HiddenReply) -> None:
        seconds = asked_wait(reply, self._now())
        if seconds is None:
            raise CaseStopped("The API limited the rate, but did not say how long to wait.")
        try:
            self.wait(seconds)
        except LimitReached:
            raise CaseStopped(
                "The API limited the rate, and asked to wait longer than the time that was left."
            ) from None

    # --- What is saved

    def _change_set(self, units: list[Unit], is_suggested: bool = False) -> int:
        """The row of this set of changes. A set that is tested again keeps its row."""
        paths = frozenset(paths_of(units))
        if paths in self._change_sets:
            return self._change_sets[paths]
        is_confirmed_group = len(units) == 1 and len(units[0].differences) > 1
        is_suggested_group = len(units) > 1 and is_suggested
        kind = "confirmed" if is_confirmed_group else "suggested" if is_suggested_group else None
        with self._database.transaction():
            row = self._database.insert("change_sets", case_id=self._case_id, group_kind=kind)
            for difference in (each for unit in units for each in unit.differences):
                self._database.insert(
                    "change_set_members",
                    change_set_id=row,
                    difference_id=self._difference_ids[difference.path],
                )
        self._change_sets[paths] = row
        return row

    def _new_test(self, kind: str, role: Role, **values: Any) -> int:
        self._refuse_if_ended()
        if "cause_id" in values:
            (cause,) = self._database.select("causes", id=values["cause_id"])
            values["change_set_id"] = cause["change_set_id"]
        return self._database.insert(
            "tests",
            case_id=self._case_id,
            setup_id=self._setup_ids[role],
            kind=kind,
            state="running",
            **values,
        )

    def _finish(self, test_id: int, result: Result, invalid_reason: str | None = None) -> None:
        self._database.update(
            "tests",
            test_id,
            state="finished",
            result=result,
            valid=int(invalid_reason is None),
            invalid_reason=invalid_reason,
            finished_at=self._now(),
        )

    def _label_the_rest(self) -> None:
        """When a case ends, no cause stays without a label."""
        for cause in self._database.select("causes", case_id=self._case_id):
            if cause["label"] is None:
                set_label(self._database, cause["id"])

    def _refuse_if_ended(self) -> None:
        if self.ended is not None:
            raise CaseStopped(self.ended)


def paths_of(units: list[Unit]) -> set[str]:
    return {difference.path for unit in units for difference in unit.differences}


def in_order(units: list[Unit], manual: Collection[str]) -> list[str]:
    """The changes in `manual` first, so nothing is changed on the server while a person is busy."""

    def place(unit: Unit) -> tuple[bool, str]:
        return not any(path in manual for path in paths_of([unit])), unit.differences[0].path

    ordered = sorted(units, key=place)
    return [difference.path for unit in ordered for difference in unit.differences]


def reason_of(problem: BaseException) -> str:
    """Words that are safe to save. A message from a library could hold case data."""
    if isinstance(problem, Declined):
        return DECLINED
    if isinstance(problem, SecretFound):
        return UNSAFE
    if isinstance(problem, CaseStopped | LimitReached | NotAsExpected | NotValid | Refused):
        return str(problem)
    if isinstance(problem, KeyboardInterrupt):
        return "The user stopped the program."
    return "The program had an error."

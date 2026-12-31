"""Approves the tests of a scoring run by itself, under strict conditions (docs/SECURITY.md 3.1).

This is the only code that may do so. It says yes only for the practice API that the scoring program
started itself, only while that program runs, and only for what its fault file defines.
"""

import json

from evaluation.practice_cases import PracticeCase
from practice_api.launcher import PracticeApi
from whodiffit.case import ROLES, Case, ManualChange, Role
from whodiffit.compare import compare_setups
from whodiffit.redact import Hider
from whodiffit.runner.guard import Refused, plan_of

CUSTOMER = "/v1/customers/{customer}/"
# How the questions begin that whodiffit asks before it reads, sends or shows something.
APPROVALS = (
    "This case wants to use these addresses and credentials.",
    "The requests of the two setups do not look like the same operation:",
    *(f"The {role} setup. These are all the requests that this case" for role in ROLES),
    *(f"A test in the {role} setup that changes data." for role in ROLES),
    "Do you want to read the exact text that could be sent from your files?",
    "\nMay this be sent to ",
)
NOT_SURE = "Are you sure that nothing was changed,"


class ScoringFailed(Exception):
    """The scoring program itself could not go on. This says nothing about whodiffit."""


class ScoringApproval:
    """Answers the questions of one run in the user's place."""

    def __init__(self, practice: PracticeCase, api: PracticeApi, case: Case):
        """It refuses a case that wants anything else than the fault file defines."""
        self._api = api
        self.failure: ScoringFailed | None = None  # what undoing afterwards could cover
        customers = practice.fault.customers
        differences = compare_setups(case)
        kept = [name.partition("setting.")[2] for name in practice.names.values()]
        allowed = {f"{CUSTOMER}settings/{name}" for name in kept if name}
        for role, customer in (("working", customers.working), ("failing", customers.failing)):
            plan = plan_of(case, differences, role)
            target = (plan["address"], plan["network"], plan["customer"])
            if target != (api.address, ["127.0.0.1"], customer.id):
                raise ScoringFailed(
                    f"The {role} target of {practice.name} is not its practice API."
                )
            for name, template in plan["templates"].items():
                is_order = template["path"].startswith(f"{CUSTOMER}orders")
                if not is_order and template["path"] not in allowed:
                    raise ScoringFailed(f"`{name}` of {practice.name} is not in its fault file.")
        if unknown := {each.path for each in differences} - practice.names.keys():
            raise ScoringFailed(f"{practice.name} has other differences: {sorted(unknown)}")
        self._by_hand = by_hand(practice, case)

    def answer(self, question: str) -> bool:
        try:
            return self._answer(question)
        except ScoringFailed as problem:
            self.failure = problem
            raise

    def _answer(self, question: str) -> bool:
        self._check_the_api_runs()
        if question in self._by_hand:
            self._api.change_setting(*self._by_hand[question])
            return True
        if question.startswith(NOT_SURE):
            return False
        if question.startswith(APPROVALS):
            return True
        raise ScoringFailed("whodiffit asked something that the scoring program does not know.")

    def look_up(self, host: str, port: int) -> list[str]:
        """The last step before each connection, so another program on this port gets nothing."""
        if self._api.process.poll() is not None or self._api.address != f"http://{host}:{port}":
            raise Refused("This is not the practice API that the scoring program started.")
        return [host]

    def _check_the_api_runs(self) -> None:
        if self._api.process.poll() is not None:
            raise ScoringFailed("The practice API has stopped, so nothing is approved any more.")


def by_hand(practice: PracticeCase, case: Case) -> dict[str, tuple]:
    """What to change for each request to the user: the customer, the setting and the new value."""
    customers = practice.fault.customers
    tokens: dict[Role, str] = {
        "working": customers.working.token,
        "failing": customers.failing.token,
    }
    hider = Hider(case.known_values(tokens))  # whodiffit hides the text in its question too
    found: dict[str, tuple] = {}
    for change in case.rules.changes:
        if not isinstance(change, ManualChange):
            continue
        name = practice.names[change.path]
        own, other = practice.fault.differences[name]
        if change.setup == "failing":
            own, other = other, own
        customer = case.rules.targets[change.setup].customer
        for text, value in ((change.what_to_do, other), (change.how_to_undo, own)):
            question = please_do(change.setup, hider.hide(text).text)
            if question in found:
                raise ScoringFailed(f"Two manual changes of {practice.name} have the same text.")
            found[question] = (customer, name.partition(".")[2], value)
    return found


def please_do(role: Role, text: str) -> str:
    return (
        f"Please do this now, in the {role} setup:\n\n"
        f"  {json.dumps(text, ensure_ascii=False)}\n\nIs it done?"
    )

"""Records, makes, confirms and undoes changes (docs/ARCHITECTURE.md section 7).

A changed setting and an item that the tested request created go through the same states. Each state
is saved before the next action. A target is blocked as long as one of its changes is not
`restored`, so nothing has to be saved for the block after something failed.
"""

import hmac
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from whodiffit.case import (
    ROLES,
    Case,
    CaseError,
    CreatedItem,
    ManualChange,
    Role,
    ServerChange,
    StatusCheck,
)
from whodiffit.compare import (
    MISSING,
    Found,
    compare_setups,
    fields_of,
    find,
    names_in,
    pointer,
    same,
)
from whodiffit.db import Database
from whodiffit.limits import LimitReached, Limits, LimitUsed, LimitValues, elapsed
from whodiffit.redact import Hidden, Hider, SecretFound, has_hidden_value
from whodiffit.runner.checks import HiddenReply, asked_wait, hidden_path, hide_check, is_rate_limit
from whodiffit.runner.guard import (
    EXAMPLE,
    NOTHING_ELSE,
    Access,
    Approvals,
    Ask,
    AskSecret,
    ItemNotCertain,
    KeptApart,
    Planned,
    Refused,
    access_of,
    approve_restore,
    fill,
    fingerprint,
    from_plan,
    new_marker,
    no_secret,
    open_access,
    other_role,
    plan_of,
    request_parts,
)
from whodiffit.runner.http import Lookup, Sender, Sent, look_up

type Definition = ServerChange | ManualChange | CreatedItem
type AskText = Callable[[str], str]  # shows a text, and returns what the user typed
# What a check shows. For a created item, `changed` means that it is there.
type Seen = Literal["original", "changed", "unclear"]


def nobody(question: str) -> str:
    """The answer if there is no person at the terminal."""
    return ""


class NotAsExpected(Exception):
    """The setting did not have the value from the case file, so it was not changed."""


@dataclass
class Change:
    """One change of this run. `state` is always the saved one."""

    id: int
    test_id: int
    role: Role
    path: str | None  # None for a created item
    definition: Definition
    state: str = "recorded"
    is_accepted: bool = False  # the API, or the user, said that the change was made
    undo_was_sent: bool = False  # or the user was asked for it. It is never simply sent again.
    ended_at: float = 0.0  # when the last request was answered or given up
    is_back: bool = False  # a check showed the original value, but `restored` is not saved yet


def reserve_for(definition: Definition) -> tuple[int, float]:
    """The most requests and seconds that undoing can take (docs/TEST_ENGINE.md section 9)."""
    # The undo, the last checks, and three looks around settling two unknown outcomes. For a
    # created item, there is one more look, because finding it is the only way to confirm it.
    requests = 1 + definition.most_checks + 3 + isinstance(definition, CreatedItem)
    seconds = requests * definition.timeout_seconds
    seconds += definition.most_checks * definition.wait_seconds
    if definition.status_check is not None:  # also asked about the change, and about undoing it
        requests += 2 * definition.most_checks
        seconds += (
            2 * definition.most_checks * (definition.timeout_seconds + definition.wait_seconds)
        )
    if definition.longest_effect_seconds is not None:  # of the change, and of undoing it
        seconds += 2 * definition.longest_effect_seconds
    elif definition.status_check is None:  # after the user says that each of them has ended
        seconds += 2 * definition.wait_seconds
    return requests, seconds


def is_checked_again(definitions: list[Definition]) -> bool:
    """Whether all settings are checked once more at the end (docs/ARCHITECTURE.md section 7)."""
    return len(definitions) > 1 and any(isinstance(each, ManualChange) for each in definitions)


def reserve_for_all(definitions: list[Definition]) -> tuple[int, float]:
    """The most requests and seconds that undoing one set of settings can take."""
    needs = [reserve_for(each) for each in definitions]
    if is_checked_again(definitions):
        needs += [
            (each.most_checks, each.most_checks * (each.timeout_seconds + each.wait_seconds))
            for each in definitions
        ]
    return sum(requests for requests, _ in needs), sum(seconds for _, seconds in needs)


class Changes:
    """Makes and undoes the changes of one case."""

    def __init__(
        self,
        case: Case,
        plans: dict[Role, dict[str, Any]],
        setup_ids: dict[Role, int],
        difference_ids: dict[str, int],
        sender: Sender,
        database: Database,
        limits: Limits,
        access: Access,
        ask: Ask,
        ask_text: AskText = nobody,
        clock: Callable[[], float] = elapsed,
        now: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._case = case
        self._plans = plans
        self._setup_ids = setup_ids
        self._difference_ids = difference_ids
        self._sender = sender
        self._database = database
        self._limits = limits
        self._access = access
        self._hider = access.hider
        self._ask = ask
        self._ask_text = ask_text
        self._clock = clock  # for measuring, because the date can be changed
        self._now = now
        self._sleep = sleep
        checks = case.rules.pass_check, case.rules.failure_check
        self._checks = [hide_check(check, access.hider) for check in checks]
        self._open: list[Change] = []
        self._made: list[Change] = []  # every setting since the last `undo_all`
        self._is_all_undone = True  # of what was undone since the last `undo_all`
        # Set when a reply could not be hidden safely. After that, only undoing goes on.
        self.is_unsafe = False
        # Whether the last `send_tested` already waited as long as a rate-limit reply asked for.
        self.has_waited = False

    # --- What the engine calls

    def hold(self, role: Role, paths: list[str]) -> None:
        """Hold back what undoing these settings needs. If it does not fit, do not start."""
        definitions = [definition_of(self._case, role, path) for path in paths]
        self._limits.hold_for_undo(*reserve_for_all(definitions))

    def make(self, test_id: int, role: Role, path: str) -> bool:
        """Change one setting to the value of the other setup. True if a check confirmed it."""
        self._refuse_if_unsafe()
        definition = definition_of(self._case, role, path)
        change = Change(0, test_id, role, path, definition)
        # Also a change that the user makes by hand needs the approval of its test.
        self._sender.check_test(Planned(role, f"check {path}"), test_id)
        # The undo can only write the value from the case file, so that must be what is there now.
        if self._look(change, "read_original", "normal") != "original":
            raise NotAsExpected(
                "A setting did not have the value from the case file, or its check gave no clear "
                "answer, so it was not changed."
            )
        self._record(change)
        self._save(change, "attempted")
        try:
            is_done = change.is_accepted = self._act(change, "apply")
        except LimitReached, Refused:
            self._save(change, "restored", {"by": "the program", "because": "it was not sent"})
            raise
        if is_done and self._confirm(change, "changed", "confirm_applied", "normal"):
            self._save(change, "applied")
            self._wait(definition.wait_seconds, "normal")
            return True
        if self.is_unsafe:  # the change stays `attempted`, so undoing it looks again
            return False
        if isinstance(definition, ManualChange) and not is_done:
            # No can also mean that the page of the provider gave no answer.
            was_not_started = self._ask(
                "Are you sure that nothing was changed, and that nothing you did can still take "
                "effect later? If you are not sure, say no."
            )
            if was_not_started and (
                self._look(change, "confirm_restored", "reserve") == "original"
            ):
                because = "it was not made, and a check shows the original value"
                self._save(change, "restored", {"by": "the user", "because": because})
                return False
        self._save(change, "unknown")
        return False

    def send_tested(self, planned: Planned, test_id: int | None, **row: Any) -> Sent | None:
        """Send the tested request once, and remove what it created.

        None means that this reading cannot be used and the test must stop: the item is not
        confirmed as gone, or the changed settings were undone before the user was asked about it.
        """
        self._refuse_if_unsafe()
        self.has_waited = False
        definition = self._case.rules.created_item
        if definition is None:
            return self._sender.send(planned, test_id=test_id, **row)
        change = Change(0, test_id, planned.role, None, definition)
        held = self._limits.held_for_undo()
        self._limits.hold_for_undo(*reserve_for(definition))
        self._record(change)
        self._save(change, "attempted")
        try:
            sent = self._send(change, planned, "normal", **row)
        except LimitReached, Refused:
            self._save(change, "restored", {"by": "the program", "because": "it was not sent"})
            self._limits.release_undo(held)
            raise
        reply = sent.reply
        change.is_accepted = reply.is_success()
        # An error does not prove that nothing was created.
        if reply.is_success() and self._look(change, "confirm_applied", "reserve") == "changed":
            self._save(change, "applied")
        else:
            self._save(change, "unknown")
        self._wait_as_asked(reply)
        still_changed = len(self._open)
        is_removed = self._undo(change)
        is_unchanged = len(self._open) == still_changed
        self._open.remove(change)  # it had its one try
        if not is_removed:
            self._is_all_undone = False
            return None
        self._limits.release_undo(held)
        return sent if is_unchanged else None

    def look_again(self) -> Seen:
        """Look once at every changed setting. The first that is not `changed` is returned."""
        looks = (self._look(change, "confirm_applied", "normal") for change in self._open)
        return next((seen for seen in looks if seen != "changed"), "changed")

    def undo_all(self) -> bool:
        """Undo everything that is still changed. True if all is restored.

        What the program changed comes first, then what the user changed, each with the last
        change first. Each change gets one try. If it fails, its target stays blocked.
        """
        self._undo_all_but(None)
        is_all_undone = self._is_all_back() and self._is_all_undone
        self._made, self._is_all_undone = [], True
        if is_all_undone:
            self._limits.release_undo()
        return is_all_undone

    def _undo_all_but(self, asking: Change | None) -> None:
        """Also comes before each question to the user while undoing `asking`.

        A person can take longer than the time held back, so nothing else may wait for the answer.
        Only manual changes wait, because each of them needs that person anyway.
        """

        def must_go_first(change: Change) -> bool:
            if asking is None:
                return True
            if change is asking or change.path is None:  # an item here is being removed right now
                return False
            return asking.path is None or not isinstance(change.definition, ManualChange)

        while others := [change for change in self._open if must_go_first(change)]:
            self._open.remove(others[-1])
            if not self._undo(others[-1]):
                self._is_all_undone = False

    def _is_all_back(self) -> bool:
        """Undoing a manual change can touch the other settings, so check them all once more."""
        waiting = [change for change in self._made if change.state != "restored"]
        if not all(change.is_back for change in waiting):
            return False
        try:
            for change in waiting:
                if not self._confirm(change, "original", "confirm_restored", "reserve"):
                    return False
        except LimitReached, Refused:
            return False
        for change in waiting:
            self._save(change, "restored")
        return True

    def _save_back(self, change: Change) -> None:
        """A check showed the original value. Until all of the set is back, it still blocks."""
        definitions = [each.definition for each in self._made]
        change.is_back = change.path is not None and is_checked_again(definitions)
        self._save(change, "not_restored" if change.is_back else "restored")

    # --- Moving from state to state

    def _record(self, change: Change) -> None:
        plan = self._plans[change.role]
        original = difference = marker = None
        if change.path is not None:
            difference = self._difference_ids[change.path]
            value = from_plan(plan["values"][change.path][change.role])
            if value is not MISSING:
                original = self._hider.hide_json(value, fields_of(change.path, plan["unordered"]))
        else:
            marker = new_marker()
        requests, seconds = reserve_for(change.definition)
        change.id = self._database.insert(
            "changes",
            test_id=change.test_id,
            setup_id=self._setup_ids[change.role],
            difference_id=difference,
            kind="created_item" if change.path is None else "setting",
            target=target_of(
                self._database.key,
                self._case,
                plan,
                change.path,
                self._access.certificates.get(change.role),
            ),
            marker=None if marker is None else self._hider.hide(marker),
            made_by="user" if isinstance(change.definition, ManualChange) else "engine",
            state="recorded",
            original_value=original,
            undo_steps=undo_steps(plan, change.path, self._access),
            reserve_requests=requests,
            reserve_seconds=seconds,
            updated_at=self._now(),
            updated_clock=self._clock(),
        )
        self._open.append(change)
        if change.path is not None:
            self._made.append(change)

    def _save(self, change: Change, state: str, settled: dict[str, Any] | None = None) -> None:
        if state == "unknown" and settled is None:  # its request was just answered or given up
            change.ended_at = self._clock()
        values: dict[str, Any] = {}
        if settled is not None:
            values["settled_by"] = self._hider.hide_json(settled)
        elif state == "undoing":  # what settled the change says nothing about undoing it
            values["settled_by"] = None
        if state in ("attempted", "undoing") and change.definition.status_check is not None:
            values["operation"] = self._hider.hide(new_marker())  # new for each request
        values |= {"updated_at": self._now(), "updated_clock": self._clock()}
        self._database.update("changes", change.id, state=state, **values)
        change.state = state
        change.undo_was_sent |= state == "undoing"

    def _undo(self, change: Change) -> bool:
        if change.state in ("recorded", "restored"):  # nothing was sent, or it is undone already
            self._save(change, "restored")
            return True
        if change.state == "not_restored":  # its undo was sent already, or must not be sent
            return False
        if change.state == "undoing":  # stopped in the middle, such as with Ctrl-C
            self._save(change, "unknown")
        if change.undo_was_sent:
            return False
        try:
            seen = None
            if change.state == "attempted":
                # It was answered, but not checked yet, such as when a limit was reached.
                if change.is_accepted:
                    seen = self._look(change, "confirm_restored", "reserve")
                self._save(change, "applied" if seen == "changed" else "unknown")
            return self._try_to_undo(change, seen)
        except LimitReached, Refused:
            # Nothing more was sent. An unknown outcome stays unknown, and both block the target.
            is_made_by_user = isinstance(change.definition, ManualChange) and change.is_accepted
            if change.state != "unknown" or is_made_by_user:
                self._save(change, "not_restored")
            return False

    def _try_to_undo(self, change: Change, seen: Seen | None) -> bool:
        if change.state == "unknown":
            if not self._settle(change, "changed", seen):
                return False
            seen = self._look(change, "confirm_restored", "reserve")
            if seen != "changed":
                # If the API said that the item exists, not finding it proves nothing.
                is_hidden = change.path is None and change.is_accepted
                is_restored = seen == "original" and not is_hidden
                if is_restored:
                    self._save_back(change)
                else:
                    self._save(change, "not_restored")
                return is_restored
        self._save(change, "undoing")
        if not self._act(change, "undo"):
            self._save(change, "unknown")
            if not self._settle(change, "original"):
                return False
        if not self._confirm(change, "original", "confirm_restored", "reserve"):
            self._save(change, "not_restored")  # it is never simply sent again
            return False
        self._save_back(change)
        self._wait(change.definition.wait_seconds, "reserve")
        return True

    def _settle(self, change: Change, wanted: Seen, seen: Seen | None = None) -> bool:
        """Whether the last request can have no more effect. A normal value alone proves nothing."""
        seen = seen or self._look(change, "confirm_restored", "reserve")
        definition = change.definition
        if definition.finished_when_seen and seen == wanted:
            self._save(change, "unknown", {"by": "a check", "because": "its effect was seen"})
            return True
        if self._has_ended(change):
            settled: dict[str, Any] | None = SAID_BY_THE_API
        elif definition.longest_effect_seconds is not None:
            longest = definition.longest_effect_seconds
            self._wait(change.ended_at + longest - self._clock(), "reserve")
            because = f"{longest:g} seconds passed, the longest it can last"
            settled = {"by": "time", "because": because}
        else:
            self._undo_all_but(change)
            (saved,) = self._database.select("changes", id=change.id)
            settled = ask_what_became_of_it(
                saved,
                definition,
                change.path,
                self._database,
                self._hider,
                self._ask,
                self._ask_text,
            )
        if settled is None:
            return False
        if settled["by"] != "time":  # it has ended, but its effect may still have to spread
            self._wait(definition.wait_seconds, "reserve")
        self._save(change, "unknown", settled)
        return True

    def _has_ended(self, change: Change) -> bool:
        """Ask the API itself, if it can tell. Not knowing the operation is no answer."""
        definition = change.definition
        if definition.status_check is None:
            return False
        planned = Planned(change.role, f"status {change.path or 'item'}")
        purpose = "confirm_cleanup" if change.path is None else "confirm_restored"
        for number in range(definition.most_checks):
            if number:
                self._wait(definition.wait_seconds, "reserve")
            sent = self._send(
                change, planned, "reserve", purpose=purpose, timeout=definition.timeout_seconds
            )
            if says_ended(definition.status_check, sent.reply, self._hider):
                return True
        return False

    # --- Requests

    def _act(self, change: Change, step: Literal["apply", "undo"]) -> bool:
        """Make or undo the change. False if nobody knows whether it happened."""
        if isinstance(change.definition, ManualChange):
            definition = change.definition
            if step == "apply":
                self._limits.check_undo_is_held()  # no request is sent, so nothing else checks it
            else:
                self._undo_all_but(change)
            steps = definition.what_to_do if step == "apply" else definition.how_to_undo
            is_done = self._ask(
                f"Please do this now, in the {change.role} setup:\n\n"
                f"  {json.dumps(self._hider.hide(steps).text, ensure_ascii=False)}\n\n"
                "Is it done?"
            )
            return is_done or step == "undo"  # if it is not undone, the next check shows it
        template = "remove item" if change.path is None else f"{step} {change.path}"
        limit: LimitUsed = "normal" if step == "apply" else "reserve"
        return self._send(
            change,
            Planned(change.role, template),
            limit,
            purpose="cleanup" if change.path is None else step,
            timeout=change.definition.timeout_seconds,
        ).reply.is_success()

    def _send(self, change: Change, planned: Planned, limit: LimitUsed, **row: Any) -> Sent:
        row = {"test_id": change.test_id, "change_id": change.id or None} | row
        try:
            return self._sender.send(planned, limit=limit, **row)
        except SecretFound:
            self.is_unsafe = True
            return Sent(0, HiddenReply(None, is_incomplete=True))  # nothing of it is used

    def _look(self, change: Change, purpose: str, limit: LimitUsed) -> Seen:
        """Read the setting, or search for the item, once."""
        if change.path is None:
            planned = Planned(change.role, "find item")
            purpose = "confirm_cleanup" if purpose == "confirm_restored" else purpose
        else:
            planned = Planned(change.role, f"check {change.path}")
        timeout = change.definition.timeout_seconds
        try:
            reply = self._send(change, planned, limit, purpose=purpose, timeout=timeout).reply
        except ItemNotCertain:
            return "unclear"
        if change.path is None:
            if not reply.is_success():
                return "unclear"
            return "changed" if self._sender.found_item(change.id) else "original"
        values = self._plans[change.role]["values"][change.path]
        return seen_value(change.definition, values, change.role, reply, self._hider)

    def _confirm(self, change: Change, wanted: Seen, purpose: str, limit: LimitUsed) -> bool:
        for number in range(change.definition.most_checks):
            if self.is_unsafe and limit == "normal":
                return False
            if number:
                self._wait(change.definition.wait_seconds, limit)
            if self._look(change, purpose, limit) == wanted:
                return True
        return False

    def _wait(self, seconds: float, limit: LimitUsed) -> None:
        if seconds > 0:
            if limit == "normal":  # waiting may not use the time held back for undoing
                self._limits.check_time(seconds)
            self._sleep(seconds)

    def _wait_as_asked(self, reply: HiddenReply) -> None:
        """If the API limits the rate, a search for the item would be refused too."""
        if not is_rate_limit(reply, *self._checks):
            return
        seconds = asked_wait(reply, self._now())
        if seconds is not None and seconds <= self._limits.seconds_left():
            self._sleep(seconds)
            self.has_waited = True

    def _refuse_if_unsafe(self) -> None:
        if self.is_unsafe:
            raise SecretFound("A reply could not be hidden safely, so no new test starts.")


SAID_BY_THE_API = {"by": "the API", "because": "its own status check says that it has ended"}


def says_ended(check: StatusCheck, reply: HiddenReply, hider: Hider) -> bool:
    if not reply.is_success() or reply.content is None:
        return False
    found = find(json.loads(reply.content.text)["body"], hidden_path(check.state_at, hider))
    names = names_in(check.state_at)
    if found is MISSING or has_hidden_value(json.dumps(found)):
        return False
    return any(same(json.loads(hider.hide_json(each, names).text), found) for each in check.ended)


def seen_value(
    definition: ServerChange | ManualChange,
    values: dict[Role, dict[str, Any]],
    role: Role,
    reply: HiddenReply,
    hider: Hider,
) -> Seen:
    """Which of the two values a check shows. Both sides are compared with their secrets hidden."""
    names = names_in(definition.value_at)

    def is_shown(value: Found, found: Found) -> bool:
        if value is MISSING or found is MISSING:
            return value is found
        return same(json.loads(hider.hide_json(value, names).text), found)

    if reply.content is None:
        return "unclear"
    if reply.status == definition.missing_status:
        found: Found = MISSING
    else:
        content = json.loads(reply.content.text)
        # An error page or a cut-off reply must not look like a setting that does not exist.
        parent = find(content["body"], hidden_path(pointer(names[:-1]), hider))
        if not reply.is_success() or not content["body_is_json"]:
            return "unclear"
        if names and not isinstance(parent, dict | list):
            return "unclear"
        found = find(content["body"], hidden_path(definition.value_at, hider))
    if is_shown(from_plan(values[role]), found):
        return "original"
    return "changed" if is_shown(from_plan(values[other_role(role)]), found) else "unclear"


# --- What is saved with a change


def definition_of(case: Case, role: Role, path: str | None) -> Definition:
    """How to undo and check this change. `path` is None for a created item."""
    if path is None and case.rules.created_item is not None:
        return case.rules.created_item
    for change in case.rules.changes:
        if change.kind != "request" and (change.setup, change.path) == (role, path):
            return change
    raise Refused("This setting has no change with an undo in case.toml.")


def target_of(
    key: bytes, case: Case, plan: dict[str, Any], path: str | None, certificate: str | None
) -> str:
    """The fingerprint of the target, and one of the whole recovery plan for this change.

    `whodiffit restore` compares both with the case folder it is given. So the folder cannot bring
    another address, value, check, waiting time or way to settle than the user approved.
    """
    names = ["find item", "remove item"] if path is None else [f"check {path}", f"undo {path}"]
    of_all_changes = ("templates", "values", "swaps", "manual")
    recovery = [
        {name: part for name, part in plan.items() if name not in of_all_changes},
        {name: plan["templates"].get(name) for name in names},
        plan["values"].get(path),
        definition_of(case, plan["setup"], path).model_dump(),
        case.rules.request_timeout_seconds,
        # What is hidden in the replies, without the credentials, which are not read yet.
        sorted(
            {known.value for known in case.known_values(dict.fromkeys(ROLES, "")) if known.value}
        ),
        case.rules.customer_id_fields,
        certificate,
    ]
    keyed = hmac.new(key, json.dumps(recovery).encode(), "sha256").hexdigest()
    return json.dumps(fingerprint(key, plan) | {"recovery_plan": keyed})


def undo_steps(plan: dict[str, Any], path: str | None, access: Access) -> Hidden:
    """What a person needs to put this back, also if nothing but the database is left."""
    role: Role = plan["setup"]

    def request(template: str) -> Any:
        finished = fill(plan, Planned(role, template), access.credentials[role], EXAMPLE)
        return request_parts(finished, access.hider)

    if path is None:
        steps = {"remove": request("remove item"), "check": request("find item")}
    elif path in plan["manual"]:
        steps = {"undo": plan["manual"][path]["undo"], "check": request(f"check {path}")}
    else:
        steps = {"undo": request(f"undo {path}"), "check": request(f"check {path}")}
    return access.hider.hide_json({"setup": role, "change": path or "a created item"} | steps)


# --- `whodiffit restore`


def leftovers(database: Database, case_id: int) -> list[dict[str, Any]]:
    """The changes of a case that are not confirmed as undone, in the order to undo them."""
    tests = [test["id"] for test in database.select("tests", case_id=case_id)]
    changes = [change for test in tests for change in database.select("changes", test_id=test)]
    left = [change for change in changes if change["state"] != "restored"]
    return sorted(left, key=lambda change: (change["made_by"] == "user", -change["id"]))


def check_restored(
    case: Case,
    case_id: int,
    database: Database,
    environment: Mapping[str, str],
    ask: Ask,
    ask_text: AskText,
    lookup: Lookup = look_up,
    now: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = elapsed,
    ask_secret: AskSecret = no_secret,
    kept_apart: KeptApart = NOTHING_ELSE,
) -> dict[int, bool]:
    """Check each leftover once. It never changes anything itself. Returns which are back.

    Nothing is saved as `restored` before all of them are back.
    """
    found = leftovers(database, case_id)
    differences = compare_setups(case)
    plans = {role: plan_of(case, differences, role) for role in ROLES}
    certificates = {role: each["certificate"] for role, each in access_of(case).items()}
    known = {
        target_of(
            database.key, case, plan, path, certificates[role] and certificates[role]["text"]
        ): (role, path)
        for role, plan in plans.items()
        for path in [*plan["values"], *([None] if plan["item"] else [])]
    }
    if any(change["target"] not in known for change in found):
        raise CaseError(
            "This folder does not have the undo plan that you approved for this change. Use the "
            "folder of that case, with the same case.toml, working.json, failing.json and "
            "certificate as then."
        )
    approvals = Approvals(database, case_id, ask)
    access = open_access(case, database, approvals, environment, ask_secret, kept_apart)
    limits = Limits(database, case_id, LimitValues())
    wanted = []
    for change in found:
        role, path = known[change["target"]]
        template = "find item" if path is None else f"check {path}"
        wanted.append((change, role, path, Planned(role, template)))
    asked = {
        change["id"]: Planned(role, f"status {path or 'item'}")
        for change, role, path, _ in wanted
        if change["operation"] is not None and is_unsettled(change)
    }
    requests = [*asked.values(), *(each[3] for each in wanted)]
    only_reading = approve_restore(plans, access, approvals, requests)
    limits.allow_restore(len(requests))
    sender = Sender(
        approvals,
        only_reading.__getitem__,
        access,
        database,
        limits,
        case.rules.request_timeout_seconds,
        lookup,
    )
    results = {}
    for change, role, path, planned in wanted:
        definition = definition_of(case, role, path)
        results[change["id"]] = False
        purpose = "confirm_cleanup" if path is None else "confirm_restored"
        options = {
            "limit": "restore",
            "timeout": definition.timeout_seconds,
            "change_id": change["id"],
            "purpose": purpose,
        }
        if is_unsettled(change):
            settled = None
            if change["id"] in asked:
                reply = sender.send(asked[change["id"]], **options).reply
                if says_ended(definition.status_check, reply, access.hider):
                    settled = SAID_BY_THE_API
            if settled is None:
                settled = has_lasted_long_enough(case, change, definition, clock())
            if settled is None:
                settled = ask_what_became_of_it(
                    change, definition, path, database, access.hider, ask, ask_text
                )
            if settled is None:
                continue
            if settled["by"] != "time":
                sleep(definition.wait_seconds)
            database.update("changes", change["id"], settled_by=access.hider.hide_json(settled))
        try:
            reply = sender.send(planned, **options).reply
        except ItemNotCertain:
            continue
        if path is None:
            is_back = reply.is_success() and not sender.found_item(change["id"])
        else:
            values = plans[role]["values"][path]
            is_back = seen_value(definition, values, role, reply, access.hider) == "original"
        results[change["id"]] = is_back
    if all(results.values()):
        for number in results:
            database.update("changes", number, state="restored", updated_at=now())
    return results


def is_unsettled(change: dict[str, Any]) -> bool:
    return change["state"] == "unknown" and change["settled_by"] is None


def has_lasted_long_enough(
    case: Case, change: dict[str, Any], definition: Definition, now: float
) -> dict[str, Any] | None:
    """Settle an unknown outcome by time, after the case ended. The date can be changed.

    The clock counts from when the computer started. If it started again since then, it shows less
    time than really passed, so this never settles too early.
    """
    if definition.longest_effect_seconds is None:
        return None
    timeout = max(definition.timeout_seconds, case.rules.request_timeout_seconds)
    longest = timeout + definition.longest_effect_seconds
    since = change["updated_clock"]
    if (now - since if now >= since else now) < longest:
        return None
    return {"by": "time", "because": f"{longest:g} seconds passed, the longest it can last"}


ONLY_READING = ("read_original", "confirm_applied", "confirm_restored", "confirm_cleanup")


def ask_what_became_of_it(
    change: dict[str, Any],
    definition: Definition,
    path: str | None,
    database: Database,
    hider: Hider,
    ask: Ask,
    ask_text: AskText,
) -> dict[str, Any] | None:
    """Let the user settle an unknown outcome, as in docs/TEST_ENGINE.md section 10."""
    requests = database.select("requests", change_id=change["id"])
    sent = [each["sent_at"] for each in requests if each["purpose"] not in ONLY_READING]
    # The user makes a manual change, so there is no request for it.
    sent_at = datetime.fromtimestamp(max(sent, default=change["updated_at"]), UTC).isoformat(
        timespec="seconds"
    )
    name = json.dumps(hider.hide(path or "a created item").text)
    where = "Find this exact operation at the provider or in its audit log."
    if definition.audit_log is not None:
        place = json.dumps(hider.hide(definition.audit_log).text, ensure_ascii=False)
        where += f" case.toml says where to look:\n\n  {place}\n\n"
    source = ask_text(
        f"Nobody knows whether the last step of change {change['id']} took effect, or still will. "
        f"It was for {name}, at {sent_at}. A normal value now does not prove that it has ended."
        f"\n\n{where} Where did you find it? Leave this empty if you did not."
    ).strip()
    if not source:
        return None
    operation = ask_text("Its operation or log ID there, or empty if there is none:").strip()
    if not ask(f"Does this source say that exactly this operation of {sent_at} has ended?"):
        return None
    return {
        "by": "the user",
        "change": change["id"],
        "target": json.loads(change["target"])["as_written"],
        "setting": path or "a created item",
        "sent_at": sent_at,
        "operation": operation or None,
        "source": source,
    }

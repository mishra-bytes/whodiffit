"""Records, makes, confirms and undoes changes (docs/ARCHITECTURE.md section 7).

A changed setting and an item that the tested request created go through the same states. Each state
is saved before the next action. A target is blocked as long as one of its changes is not
`restored`, so nothing has to be saved for the block after something failed.
"""

import hmac
import json
import secrets
import string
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
)
from whodiffit.compare import MISSING, Found, compare_setups, find, names_in, pointer, same
from whodiffit.db import Database
from whodiffit.limits import LimitReached, Limits, LimitUsed, LimitValues
from whodiffit.redact import Hidden, Hider, SecretFound
from whodiffit.runner.checks import HiddenReply, hidden_path
from whodiffit.runner.guard import (
    EXAMPLE,
    Access,
    Approvals,
    Ask,
    ItemNotCertain,
    Planned,
    Refused,
    approve_restore,
    fill,
    fingerprint,
    from_plan,
    open_access,
    other_role,
    plan_of,
    request_parts,
)
from whodiffit.runner.http import Lookup, Sender, look_up

type Definition = ServerChange | ManualChange | CreatedItem
# What a check shows. For a created item, `changed` means that it is there.
type Seen = Literal["original", "changed", "unclear"]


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
    is_accepted: bool = False  # the API said that it created the item
    ended_at: float = 0.0  # when the last request was answered or given up


def reserve_for(definition: Definition) -> tuple[int, float]:
    """The most requests and seconds that undoing can take (docs/TEST_ENGINE.md section 9)."""
    # The undo, the last checks, and three looks around settling two unknown outcomes. For a
    # created item, there is one more look, because finding it is the only way to confirm it.
    requests = 1 + definition.most_checks + 3 + isinstance(definition, CreatedItem)
    seconds = requests * definition.timeout_seconds
    seconds += definition.most_checks * definition.wait_seconds
    if definition.longest_effect_seconds is not None:  # of the change, and of undoing it
        seconds += 2 * definition.longest_effect_seconds
    return requests, seconds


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
        self._now = now
        self._sleep = sleep
        self._open: list[Change] = []
        # Set when a reply could not be hidden safely. After that, only undoing goes on.
        self.is_unsafe = False

    # --- What the engine calls

    def hold(self, role: Role, paths: list[str]) -> None:
        """Hold back what undoing these settings needs. If it does not fit, do not start."""
        definitions = [self._definition(role, path) for path in paths]
        needs = [reserve_for(each) for each in definitions]
        self._limits.hold_for_undo(sum(n for n, _ in needs), sum(s for _, s in needs))

    def make(self, test_id: int, role: Role, path: str) -> bool:
        """Change one setting to the value of the other setup. True if a check confirmed it."""
        self._refuse_if_unsafe()
        definition = self._definition(role, path)
        change = Change(0, test_id, role, path, definition)
        # Also a change that the user makes by hand needs the approval of its test.
        self._sender.check_test(Planned(role, f"check {path}"), test_id)
        # The undo can only write the value from the case file, so that must be what is there now.
        if self._look(change, "read_original", "normal") != "original":
            raise NotAsExpected("A setting did not have the value from the case file.")
        self._record(change)
        self._save(change, "attempted")
        try:
            is_done = self._act(change, "apply")
        except LimitReached, Refused:
            self._save(change, "restored", {"by": "the program", "because": "it was not sent"})
            raise
        if is_done and self._confirm(change, "changed", "confirm_applied", "normal"):
            self._save(change, "applied")
            self._wait(definition.wait_seconds)
            return True
        if isinstance(definition, ManualChange) and not is_done:
            if self._look(change, "confirm_restored", "reserve") == "original":
                because = "it was not made, and a check shows the original value"
                self._save(change, "restored", {"by": "the user", "because": because})
                return False
        self._save(change, "unknown")
        return False

    def send_tested(self, planned: Planned, test_id: int | None, **row: Any) -> HiddenReply | None:
        """Send the tested request once, and remove what it created.

        None means that the item is not confirmed as gone, so the target is now blocked.
        """
        self._refuse_if_unsafe()
        definition = self._case.rules.created_item
        if definition is None:
            return self._sender.send(planned, test_id=test_id, **row).reply
        change = Change(0, test_id, planned.role, None, definition)
        held = self._limits.held_for_undo()
        self._limits.hold_for_undo(*reserve_for(definition))
        self._record(change)
        self._save(change, "attempted")
        try:
            reply = self._send(change, planned, "normal", **row)
        except LimitReached, Refused:
            self._save(change, "restored", {"by": "the program", "because": "it was not sent"})
            self._limits.release_undo(held)
            raise
        change.is_accepted = reply.is_success()
        # An error does not prove that nothing was created.
        if reply.is_success() and self._look(change, "confirm_applied", "reserve") == "changed":
            self._save(change, "applied")
        else:
            self._save(change, "unknown")
        if not self._undo(change):
            return None
        self._limits.release_undo(held)
        return reply

    def undo_all(self) -> bool:
        """Undo everything that is still changed, the last change first. True if all is restored.

        Each change gets one try. If it fails, its target stays blocked.
        """
        results = []
        while self._open:
            results.append(self._undo(self._open.pop()))
        if all(results):
            self._limits.release_undo()
        return all(results)

    # --- Moving from state to state

    def _record(self, change: Change) -> None:
        plan = self._plans[change.role]
        original = difference = marker = None
        if change.path is not None:
            difference = self._difference_ids[change.path]
            value = from_plan(plan["values"][change.path][change.role])
            if value is not MISSING:
                original = self._hider.hide_json(value, names_in(change.path))
        else:
            letters = "".join(secrets.choice(string.ascii_lowercase) for _ in range(12))
            marker = f"whodiffit-{letters}"
        change.id = self._database.insert(
            "changes",
            test_id=change.test_id,
            setup_id=self._setup_ids[change.role],
            difference_id=difference,
            kind="created_item" if change.path is None else "setting",
            target=target_of(self._database.key, plan, change.path),
            marker=None if marker is None else self._hider.hide(marker),
            made_by="user" if isinstance(change.definition, ManualChange) else "engine",
            state="recorded",
            original_value=original,
            undo_steps=undo_steps(plan, change.path, self._access),
            updated_at=self._now(),
        )
        self._open.append(change)

    def _save(self, change: Change, state: str, settled: dict[str, Any] | None = None) -> None:
        if state == "unknown" and settled is None:  # its request was just answered or given up
            change.ended_at = self._now()
        values: dict[str, Any] = {}
        if settled is not None:
            values["settled_by"] = self._hider.hide_json(settled)
        elif state == "undoing":  # what settled the change says nothing about undoing it
            values["settled_by"] = None
        self._database.update("changes", change.id, state=state, updated_at=self._now(), **values)
        change.state = state

    def _undo(self, change: Change) -> bool:
        if change.state in ("recorded", "restored"):  # nothing was sent, or it is undone already
            self._save(change, "restored")
            return True
        if change.state in ("attempted", "undoing"):  # stopped in the middle, such as with Ctrl-C
            was_undoing = change.state == "undoing"
            self._save(change, "unknown")
            if was_undoing:  # it is never simply sent again
                return False
        try:
            return self._try_to_undo(change)
        except LimitReached, Refused:
            # Nothing more was sent. An unknown outcome stays unknown, and both block the target.
            if change.state != "unknown":
                self._save(change, "not_restored")
            return False

    def _try_to_undo(self, change: Change) -> bool:
        if change.state == "unknown":
            if not self._settle(change, "changed"):
                return False
            seen = self._look(change, "confirm_restored", "reserve")
            if seen != "changed":
                # If the API said that the item exists, not finding it proves nothing.
                is_restored = seen == "original" and not change.is_accepted
                self._save(change, "restored" if is_restored else "not_restored")
                return is_restored
        self._save(change, "undoing")
        if not self._act(change, "undo"):
            self._save(change, "unknown")
            if not self._settle(change, "original"):
                return False
        if not self._confirm(change, "original", "confirm_restored", "reserve"):
            self._save(change, "not_restored")  # it is never simply sent again
            return False
        self._save(change, "restored")
        self._wait(change.definition.wait_seconds)
        return True

    def _settle(self, change: Change, wanted: Seen) -> bool:
        """Whether the last request can have no more effect. A normal value alone proves nothing."""
        seen = self._look(change, "confirm_restored", "reserve")
        definition = change.definition
        if definition.finished_when_seen and seen == wanted:
            self._save(change, "unknown", {"by": "a check", "because": "its effect was seen"})
            return True
        if definition.longest_effect_seconds is None:
            return False
        self._wait(change.ended_at + definition.longest_effect_seconds - self._now())
        because = f"{definition.longest_effect_seconds:g} seconds passed, the longest it can last"
        self._save(change, "unknown", {"by": "time", "because": because})
        return True

    # --- Requests

    def _definition(self, role: Role, path: str) -> ServerChange | ManualChange:
        for change in self._case.rules.changes:
            if change.kind != "request" and (change.setup, change.path) == (role, path):
                return change
        raise Refused("This setting has no change with an undo in case.toml.")

    def _act(self, change: Change, step: Literal["apply", "undo"]) -> bool:
        """Make or undo the change. False if nobody knows whether it happened."""
        if isinstance(change.definition, ManualChange):
            definition = change.definition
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
        ).is_success()

    def _send(self, change: Change, planned: Planned, limit: LimitUsed, **row: Any) -> HiddenReply:
        row = {"test_id": change.test_id, "change_id": change.id or None} | row
        try:
            return self._sender.send(planned, limit=limit, **row).reply
        except SecretFound:
            self.is_unsafe = True
            return HiddenReply(None, is_incomplete=True)

    def _look(self, change: Change, purpose: str, limit: LimitUsed) -> Seen:
        """Read the setting, or search for the item, once."""
        if change.path is None:
            planned = Planned(change.role, "find item")
            purpose = "confirm_cleanup" if purpose == "confirm_restored" else purpose
        else:
            planned = Planned(change.role, f"check {change.path}")
        timeout = change.definition.timeout_seconds
        try:
            reply = self._send(change, planned, limit, purpose=purpose, timeout=timeout)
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
            if number:
                self._wait(change.definition.wait_seconds)
            if self._look(change, purpose, limit) == wanted:
                return True
        return False

    def _wait(self, seconds: float) -> None:
        if seconds > 0:
            self._sleep(seconds)

    def _refuse_if_unsafe(self) -> None:
        if self.is_unsafe:
            raise SecretFound("A reply could not be hidden safely, so no new test starts.")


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


def target_of(key: bytes, plan: dict[str, Any], path: str | None) -> str:
    """The fingerprint of the target, and one of everything that defines this change."""
    names = ["find item", "remove item"] if path is None else [f"check {path}", f"undo {path}"]
    definition = [
        plan["address"],
        plan["customer"],
        {name: plan["templates"].get(name) for name in names},
        plan["values"].get(path),
        plan["manual"].get(path),
        plan["item"],
    ]
    keyed = hmac.new(key, json.dumps(definition).encode(), "sha256").hexdigest()
    return json.dumps(fingerprint(key, plan) | {"definition": keyed})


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
    """The changes of a case that are not confirmed as undone."""
    tests = [test["id"] for test in database.select("tests", case_id=case_id)]
    changes = [change for test in tests for change in database.select("changes", test_id=test)]
    return [change for change in changes if change["state"] != "restored"]


def check_restored(
    case: Case,
    case_id: int,
    database: Database,
    environment: Mapping[str, str],
    ask: Ask,
    ask_text: Callable[[str], str],
    lookup: Lookup = look_up,
    now: Callable[[], float] = time.time,
) -> dict[int, bool]:
    """Check each leftover once. It never changes anything itself. Returns which are restored."""
    found = leftovers(database, case_id)
    differences = compare_setups(case)
    plans = {role: plan_of(case, differences, role) for role in ROLES}
    known = {
        target_of(database.key, plan, path): (role, path)
        for role, plan in plans.items()
        for path in [*plan["values"], *([None] if plan["item"] else [])]
    }
    if any(change["target"] not in known for change in found):
        raise CaseError(
            "This folder does not describe the change that has to be undone. Use the folder of "
            "that case, with the same case.toml, working.json and failing.json as then."
        )
    approvals = Approvals(database, case_id, ask)
    access = open_access(case, database, approvals, environment)
    limits = Limits(database, case_id, LimitValues())
    wanted = []
    for change in found:
        role, path = known[change["target"]]
        template = "find item" if path is None else f"check {path}"
        wanted.append((change, role, path, Planned(role, template)))
    only_reading = approve_restore(plans, access, approvals, [each[3] for each in wanted])
    limits.allow_restore(len(wanted))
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
        definition = case.rules.created_item
        if path is not None:
            (definition,) = [
                each
                for each in case.rules.changes
                if each.kind != "request" and (each.setup, each.path) == (role, path)
            ]
        results[change["id"]] = False
        if change["state"] == "unknown" and change["settled_by"] is None:
            settled = settle_later(case, database, change, definition, path, now(), ask, ask_text)
            if settled is None:
                continue
            database.update("changes", change["id"], settled_by=access.hider.hide_json(settled))
        try:
            reply = sender.send(
                planned,
                limit="restore",
                timeout=definition.timeout_seconds,
                change_id=change["id"],
                purpose="confirm_cleanup" if path is None else "confirm_restored",
            ).reply
        except ItemNotCertain:
            continue
        if path is None:
            is_back = reply.is_success() and not sender.found_item(change["id"])
        else:
            values = plans[role]["values"][path]
            is_back = seen_value(definition, values, role, reply, access.hider) == "original"
        if is_back:
            database.update("changes", change["id"], state="restored", updated_at=now())
        results[change["id"]] = is_back
    return results


def settle_later(
    case: Case,
    database: Database,
    change: dict[str, Any],
    definition: Definition,
    path: str | None,
    now: float,
    ask: Ask,
    ask_text: Callable[[str], str],
) -> dict[str, Any] | None:
    """Settle an unknown outcome after the case ended, by time or by the user."""
    if definition.longest_effect_seconds is not None:
        timeout = max(definition.timeout_seconds, case.rules.request_timeout_seconds)
        longest = timeout + definition.longest_effect_seconds
        if now >= change["updated_at"] + longest:
            because = f"{longest:g} seconds passed, the longest it can last"
            return {"by": "time", "because": because}
    requests = database.select("requests", change_id=change["id"])
    sent = max((each["sent_at"] or 0 for each in requests), default=0) or change["updated_at"]
    sent_at = datetime.fromtimestamp(sent, UTC).isoformat(timespec="seconds")
    name = json.dumps(path or "a created item")
    source = ask_text(
        f"Nobody knows whether the last request of change {change['id']} took effect, or still "
        f"will. It was for {name} and was sent at {sent_at}. A normal value now does not prove "
        "that it has ended.\n\nFind this exact operation at the provider or in its audit log. "
        "Where did you find it? Leave this empty if you did not."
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

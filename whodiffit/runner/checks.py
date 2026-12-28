"""Decides whether a reply is a pass, the target failure or unclear (docs/PRD.md section 4.1)."""

import json
from dataclasses import dataclass
from datetime import UTC
from email.utils import parsedate_to_datetime
from typing import Literal

from pydantic import JsonValue

from whodiffit.case import Case, CaseError, ReplyCheck, Response
from whodiffit.compare import MISSING, Found, find, names_in, pointer, same
from whodiffit.redact import Hidden, Hider, has_hidden_value

type Result = Literal["pass", "target failure", "unclear"]


@dataclass(frozen=True)
class HiddenReply:
    """A reply after its secrets are hidden. This is also what is saved."""

    status: int | None
    content: Hidden | None = None  # JSON with `status`, `headers` and `body`
    timed_out: bool = False
    # Part of the reply was left out, for example because it was too large.
    is_incomplete: bool = False

    def is_success(self) -> bool:
        return self.status is not None and 200 <= self.status < 300


@dataclass(frozen=True)
class HiddenCheck:
    """A check whose expected values went through the same hiding as the replies."""

    status: int | None
    body: dict[str, JsonValue]
    exists: tuple[str, ...]
    timeout: bool


def hide_check(check: ReplyCheck, hider: Hider) -> HiddenCheck:
    # The places are compared with hidden replies, so their names are hidden in the same way.
    body = {
        hidden_path(path, hider): json.loads(hider.hide_json(value, names_in(path)).text)
        for path, value in check.body.items()
    }
    exists = tuple(hidden_path(path, hider) for path in check.exists)
    return HiddenCheck(check.status, body, exists, check.timeout)


def hidden_path(path: str, hider: Hider) -> str:
    return pointer(tuple(hider.hide(name).text for name in names_in(path)))


def hide_reply(response: Response, hider: Hider) -> HiddenReply:
    content = {"status": response.status, "headers": response.headers, "body": response.body}
    return HiddenReply(response.status, hider.hide_json(content))


def classify(reply: HiddenReply, passes: HiddenCheck, fails: HiddenCheck) -> Result:
    """The fixed checks decide, whatever anybody expected."""
    outcome = matches(reply, passes), matches(reply, fails)
    if outcome == (True, False):
        return "pass"
    if outcome == (False, True):
        return "target failure"
    return "unclear"


def matches(reply: HiddenReply, check: HiddenCheck) -> bool | None:
    """None means that it cannot be known, because something was hidden or left out."""
    if check.timeout or reply.timed_out:
        return check.timeout and reply.timed_out
    if reply.status != check.status:
        return False
    if reply.is_incomplete or reply.content is None:
        return None
    body = json.loads(reply.content.text)["body"]
    answers = [is_there(body, path) for path in check.exists]
    for path, expected in check.body.items():
        found = find(body, path)
        if same(found, expected):
            answers.append(True)
        elif found is MISSING:
            answers.append(is_there(body, path))
        else:
            # A hidden value that the check does not name could mean anything.
            answers.append(None if has_hidden_value(json.dumps(found)) else False)
    return False if False in answers else None if None in answers else True


def is_there(body: Found, path: str) -> bool | None:
    """None if the place would be inside something that was hidden as a whole."""
    names = names_in(path)
    for length in range(len(names) + 1):
        found = find(body, pointer(names[:length]))
        if found is MISSING:
            return False
        if length < len(names) and isinstance(found, str) and has_hidden_value(found):
            return None
    return True


def is_rate_limit(reply: HiddenReply, passes: HiddenCheck, fails: HiddenCheck) -> bool:
    """Such a reply is not a reading, unless it is what the case is about."""
    return reply.status == 429 and classify(reply, passes, fails) == "unclear"


def asked_wait(reply: HiddenReply, now: float) -> float | None:
    """The seconds that a rate-limit reply asks for, or None if it does not say it clearly."""
    headers = {} if reply.content is None else json.loads(reply.content.text)["headers"]
    text = headers.get("retry-after")
    if not isinstance(text, str):
        return None
    if text.isascii() and text.isdecimal():
        return float(text)
    try:
        until = parsedate_to_datetime(text)
    except ValueError:
        return None
    if until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    return max(0.0, until.timestamp() - now)


def check_last_responses(case: Case, hider: Hider) -> None:
    """The checks must recognise the last known response of each setup, or the case is refused."""
    checks = hide_check(case.rules.pass_check, hider), hide_check(case.rules.failure_check, hider)
    for role, expected in (("working", "pass"), ("failing", "target failure")):
        result = classify(hide_reply(case.setups[role].response, hider), *checks)
        if result != expected:
            raise CaseError(
                f"The last known response of the {role} setup should be a {expected}, but the "
                f"checks in case.toml say {result}. Correct `pass` and `failure`, or the response."
            )

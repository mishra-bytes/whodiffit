"""The only place that tracks and enforces the four limits (docs/ARCHITECTURE.md section 10).

Work is reserved here before it starts. If a reservation is refused, the work does not happen. What
was used is always counted from saved rows, so a crash does not give anything back.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

from whodiffit.db import Database, Value


@dataclass(frozen=True)
class LimitValues:
    """The defaults the owner approved. The user can change them in `case.toml`."""

    requests: int = 600
    seconds: float = 60 * 60
    ai_calls: int = 25
    ai_cost: int = 2_000_000  # in millionths of a US dollar


class LimitReached(Exception):
    """The reservation does not fit, so the work must not start."""


class Limits:
    """The limits of one case. The time starts when this is made."""

    def __init__(
        self,
        database: Database,
        case_id: int,
        values: LimitValues,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._database = database
        self._case_id = case_id
        self._values = values
        self._clock = clock
        self._end = clock() + values.seconds
        # Kept back for undoing. Nothing else may use it.
        self._held_requests = 0
        self._held_seconds = 0.0

    def seconds_left(self) -> float:
        """Time for ordinary work, without the part that is held back for undoing."""
        return self._end - self._clock() - self._held_seconds

    def requests_left(self) -> int:
        """Requests for ordinary work, without the part that is held back for undoing."""
        used, _, _ = self._database.used(self._case_id)
        return self._values.requests - used - self._held_requests

    def check_time(self, seconds: float) -> None:
        """Ask this before waiting."""
        if seconds > self.seconds_left():
            raise LimitReached("The time limit of this case would be passed.")

    def hold_for_undo(self, requests: int, seconds: float) -> None:
        """Hold back what undoing a change needs, before the change is made."""
        if requests > self.requests_left():
            raise LimitReached("There are not enough requests left to undo this change.")
        if seconds > self.seconds_left():
            raise LimitReached("There is not enough time left to undo this change.")
        self._held_requests += requests
        self._held_seconds += seconds

    def release_undo(self) -> None:
        """Give back what is still held. Only for when every change is confirmed as undone."""
        self._held_requests = 0
        self._held_seconds = 0.0

    def reserve_request(self, timeout: float, *, for_undo: bool = False, **row: Value) -> int:
        """Count one attempt before it is sent. Returns its row in `requests`."""
        with self._database.transaction():
            if for_undo:
                if self._held_requests < 1:
                    raise LimitReached("The requests held back for undoing are used up.")
                if timeout > self._end - self._clock():
                    raise LimitReached("The time held back for undoing is used up.")
            else:
                self.check_time(timeout)
                if self.requests_left() < 1:
                    raise LimitReached("The request limit of this case is reached.")
            request_id = self._database.insert(
                "requests",
                case_id=self._case_id,
                sequence=self._database.next_number("requests", "sequence", self._case_id),
                limit_used="reserve" if for_undo else "normal",
                **row,
            )
        if for_undo:
            self._held_requests -= 1
            self._held_seconds = max(0.0, self._held_seconds - timeout)
        return request_id

    def reserve_ai_call(self, highest_cost: int, longest_seconds: float) -> int:
        """Count one AI call at its highest cost. Returns its row in `steps`."""
        with self._database.transaction():
            self.check_time(longest_seconds)
            _, calls, cost = self._database.used(self._case_id)
            if calls >= self._values.ai_calls:
                raise LimitReached("The limit of agent steps is reached.")
            if cost + highest_cost > self._values.ai_cost:
                raise LimitReached("The next AI call might not fit in the spending limit.")
            return self._database.insert(
                "steps",
                case_id=self._case_id,
                number=self._database.next_number("steps", "number", self._case_id),
                kind="reply",
                cost=highest_cost,
            )

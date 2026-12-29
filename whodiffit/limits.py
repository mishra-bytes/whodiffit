"""The only place that tracks and enforces the four limits (docs/ARCHITECTURE.md section 10).

Work is reserved here before it starts. If a reservation is refused, the work does not happen. What
was used is always counted from saved rows, so a crash does not give anything back.
"""

import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from whodiffit.db import Database, Value

# `reserve` is only for undoing, and `restore` only for the checks of `whodiffit restore`.
type LimitUsed = Literal["normal", "reserve", "restore"]


# `time.monotonic()` stands still while the computer sleeps, so closing the lid would stretch every
# limit. These two clocks go on, and setting the date does not move them.
CLOCK = time.CLOCK_BOOTTIME if sys.platform == "linux" else time.CLOCK_MONOTONIC_RAW


def elapsed() -> float:
    """Seconds since a fixed moment. Sleep counts, and changing the date does not matter."""
    return time.clock_gettime(CLOCK)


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
        clock: Callable[[], float] = elapsed,
    ):
        self._database = database
        self._case_id = case_id
        self._values = values
        self._clock = clock
        self._end = clock() + values.seconds
        # Kept back for undoing. Nothing else may use it.
        self._held_requests = 0
        self._held_seconds = 0.0
        self._restore_requests = 0

    def seconds_left(self) -> float:
        """Time for ordinary work, without the part that is held back for undoing."""
        return self._end - self._clock() - self._held_seconds

    def requests_left(self) -> int:
        """Requests for ordinary work, without the part that is held back for undoing."""
        used, _, _ = self._database.used(self._case_id)
        return self._values.requests - used - self._held_requests

    def ai_left(self) -> tuple[int, int]:
        """Agent steps, and money in millionths of a US dollar."""
        _, calls, cost = self._database.used(self._case_id)
        return self._values.ai_calls - calls, self._values.ai_cost - cost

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

    def held_for_undo(self) -> tuple[int, float]:
        return self._held_requests, self._held_seconds

    def release_undo(self, still_needed: tuple[int, float] = (0, 0.0)) -> None:
        """Give back what is still held, once what it was for is confirmed as undone."""
        self._held_requests = min(self._held_requests, still_needed[0])
        self._held_seconds = min(self._held_seconds, still_needed[1])

    def check_undo_is_held(self) -> None:
        """The last check before anything is changed, whatever the caller did before."""
        requests, seconds = self._database.needed_for_undo(self._case_id)
        # Adding up seconds in another order can change the last digits.
        if requests > self._held_requests or seconds > self._held_seconds + 0.001:
            raise LimitReached("What undoing this change needs was not held back.")
        if self.requests_left() < 0 or self.seconds_left() < 0:
            raise LimitReached("There is not enough left to undo this change.")

    def allow_restore(self, requests: int) -> None:
        """The small limit of `whodiffit restore`, which the user approves each time."""
        self._restore_requests = requests

    def reserve_request(self, timeout: float, *, limit: LimitUsed = "normal", **row: Value) -> int:
        """Count one attempt before it is sent. Returns its row in `requests`."""
        with self._database.transaction():
            if limit == "restore":
                if self._restore_requests < 1:
                    raise LimitReached("The approved checks are used up.")
            elif limit == "reserve":
                if self._held_requests < 1:
                    raise LimitReached("The requests held back for undoing are used up.")
            elif self.requests_left() < 1:
                raise LimitReached("The request limit of this case is reached.")
            self._check_time_for(timeout, limit)
            request_id = self._database.insert(
                "requests",
                case_id=self._case_id,
                sequence=self._database.next_number("requests", "sequence", self._case_id),
                limit_used=limit,
                **row,
            )
        if limit == "restore":
            self._restore_requests -= 1
        if limit == "reserve":
            self._held_requests -= 1
            self._held_seconds = max(0.0, self._held_seconds - timeout)
        # Again, because saving it can take long on a slow disk.
        self._check_time_for(timeout, limit)
        return request_id

    def _check_time_for(self, timeout: float, limit: LimitUsed) -> None:
        if limit == "normal":
            self.check_time(timeout)
        elif limit == "reserve" and timeout > self._end - self._clock():
            raise LimitReached("The time held back for undoing is used up.")

    def reserve_ai_call(self, highest_cost: int, longest_seconds: float) -> int:
        """Count one AI call at its highest cost. Returns its row in `steps`."""
        with self._database.transaction():
            self.check_time(longest_seconds)
            _, calls, cost = self._database.used(self._case_id)
            if calls >= self._values.ai_calls:
                raise LimitReached("The limit of agent steps is reached.")
            if cost + highest_cost > self._values.ai_cost:
                raise LimitReached("The next AI call might not fit in the spending limit.")
            row = self._database.insert(
                "steps",
                case_id=self._case_id,
                number=self._database.next_number("steps", "number", self._case_id),
                kind="reply",
                cost=highest_cost,
            )
        self.check_time(longest_seconds)  # again, because the computer could have slept
        return row

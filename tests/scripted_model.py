"""Stands in for an AI model: it returns prepared replies and keeps every request it gets."""

import itertools
import json
from collections.abc import Callable
from typing import Any

import own_home  # noqa: F401  (gives a script a temporary home folder)

from whodiffit.agent.loop import Call, Highest, Reply, Request

DOLLAR = 1_000_000
CENTS_5 = 50_000
numbers = itertools.count(1)


def asks(*calls: tuple[str, dict[str, Any]], text: str = "", **more: Any) -> Reply:
    """A reply with these tool calls. Like every prepared reply, it costs 5 cents."""
    made = tuple(Call(f"call-{next(numbers)}", name, arguments) for name, arguments in calls)
    return says(text, calls=made, **more)


def says(text: str, **more: Any) -> Reply:
    return Reply(text, **{"cost": CENTS_5, "usage": {"input": 4_000, "output": 500}} | more)


COMPARE = "compare_setups", {"why": "List differences"}
SEARCH = "run_test", {"why": "Try remaining changes", "action": "search"}


def suggest(*units: str, **more: Any) -> tuple[str, dict[str, Any]]:
    given = {"why": f"Check {units[0]}", "quotes": [], "suggested_fix": f"Align {units[0]}"}
    return "suggest_cause", {"units": list(units)} | given | more


def test_of(cause: str, **more: Any) -> tuple[str, dict[str, Any]]:
    return "run_test", {"why": f"Test {cause}", "action": "test_cause", "cause": cause} | more


def look_in(where: str, query: str = "needle") -> tuple[str, dict[str, Any]]:
    return "search_evidence", {"why": "Inspect files", "where": where, "query": query}


class ScriptedModel:
    """Each prepared reply is a `Reply`, an error to raise, or a function that makes a reply."""

    provider = "PaperCloud"
    name = "PC-7"
    data_terms = "https://terms.test/pc7"

    def __init__(
        self,
        *script: Reply | Exception | Callable[[], Reply],
        context: int = 64_000,
        highest: Callable[[int], Highest | None] = lambda number: Highest(24_000, 400_000),
    ):
        self.settings = {"effort": "high"}
        self.context = context
        self.script = list(script)
        self.requests: list[Request] = []
        self._highest = highest

    def highest(self, request: Request) -> Highest | None:
        return self._highest(len(self.requests) + 1)

    def text_of(self, request: Request) -> str:
        return "\n".join([request.instructions, *(each.description for each in request.tools)])

    def reply(self, request: Request, seconds: float) -> Reply:
        assert seconds == 180
        self.requests.append(request)
        assert self.script, "the loop asked for a reply that no test prepared"
        prepared = self.script.pop(0)
        if isinstance(prepared, BaseException):
            raise prepared
        return prepared() if callable(prepared) else prepared

    def was_told(self, number: int = -1) -> list[dict[str, Any]]:
        """The answers in the newest message of one request, the first call first."""
        told = self.requests[number].messages[-1]
        return [json.loads(told.text)] if told.text else [json.loads(t) for _, t in told.answers]

    def everything_sent(self) -> str:
        return "\n".join(map(repr, self.requests))

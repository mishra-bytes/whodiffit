"""Runs the agent: one AI call and one tool at a time (docs/INVESTIGATOR.md sections 3 and 6).

The model is never trusted. It gets the instructions, the conversation and the names of the tools.
Everything it writes is hidden before it is saved or sent back, and only the tools can do anything.
"""

import json
import logging
import re
from asyncio import Runner
from collections.abc import Awaitable, Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from importlib.resources import files
from signal import SIGINT, signal
from typing import Any, Protocol

from mcp import types
from mcp.client import Client
from mcp.shared.exceptions import MCPError

from whodiffit.agent.tools import TOOLS, Tools, described, server_of
from whodiffit.db import Database
from whodiffit.limits import LimitReached, Limits
from whodiffit.redact import Hidden, Hider, SecretFound, UnsafeValue

# The user never sees a library's own text, such as its warning after the last tool of a case.
for name in ("mcp", "client"):  # the second is that of `mcp.client.session`
    logging.getLogger(name).setLevel(logging.CRITICAL + 1)

INSTRUCTIONS = "revision-1.txt"  # a change is a new file, because each case saves this name
MOST_OUTPUT = 8_000  # tokens of one reply, with any hidden reasoning
LONGEST_CALL = 180  # seconds
MOST_FAILED = 3  # replies in a row
FIRST_WAIT = 2  # seconds before another try, if the provider does not say how long
MOST_ERRORS = 3  # of the provider in a row: one call, and at most two more tries
MOST_WORDS = 300  # in the closing note
MOST_LEVELS = 100  # of nested arguments. The MCP library fails at about 250.

NOT_COMPLETE = "Your last reply was not complete, so nothing in it ran."
ONE_AT_A_TIME = "Not run. Ask for one tool at a time."
REMINDER = (
    "Nothing is Verified, and you have not used the search yet. `run_test` with the action "
    "`search` looks for a cause without you. If you do not want it, reply without a tool again."
)
TIME_IS_OVER = "The time limit of this case is reached."
TOO_LONG = "The conversation is too long for the AI model, so the investigation ended."
NO_HIGHEST_COST = "The highest cost of the next AI call cannot be worked out, so it was not sent."
COST_TOO_HIGH = (
    "An AI call cost more than the highest cost that was worked out for it, so the investigation "
    "ended. The rule for the cost of this model is wrong."
)
PROVIDER_ERROR = "The AI provider returned an error."
PROVIDER_FAILED = "The AI provider failed, so the investigation ended."
REPLIES_FAILED = f"{MOST_FAILED} replies of the AI in a row could not be used."
NOT_A_NOTE = "The AI asked for a tool instead of writing the closing note. Its reply was discarded."


# --- What every AI provider must offer


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    arguments: Any  # not checked yet


@dataclass(frozen=True)
class Reply:
    text: str = ""
    calls: tuple[Call, ...] = ()
    is_complete: bool = True  # False if it was cut off, refused or stopped by an error
    # In millionths of a US dollar, rounded up. None if the provider returned no token count.
    cost: int | None = None
    usage: dict[str, int] = field(default_factory=dict)
    stop: str = ""  # why it ended, in one of the words that `provider.py` knows
    # What the provider needs back, such as its own reasoning. It is never saved or shown.
    private: Any = field(default=None, repr=False)


@dataclass(frozen=True)
class Told:
    """What the program says to the model."""

    text: str | None = None
    answers: tuple[tuple[str, str], ...] = ()  # the ID of each call, and what came of it


@dataclass(frozen=True)
class Request:
    """One AI call. The next one has the same messages, unchanged, and then the new ones."""

    instructions: str
    tools: tuple[Tool, ...]
    messages: tuple[Told | Reply, ...]
    most_output: int = MOST_OUTPUT
    # Without `tools`: those of the earlier calls. The model may not use them any more.
    offered_before: tuple[Tool, ...] = ()


@dataclass(frozen=True)
class Highest:
    """What a call can take at most (docs/INVESTIGATOR.md section 8.1)."""

    input_tokens: int
    cost: int  # in millionths of a US dollar


class ProviderError(Exception):
    """Its text is never saved or shown, but `status` is: the HTTP status, if there was one."""

    def __init__(self, text: str = "", status: int | None = None):
        super().__init__(text)
        self.status = status


class TemporaryError(ProviderError):
    """The provider may answer if it is asked again, after `wait` seconds if it said how long."""

    def __init__(self, text: str = "", status: int | None = None, wait: float | None = None):
        super().__init__(text, status)
        self.wait = wait


class ProviderFailed(ProviderError):
    """Asking again does not help."""


class Model(Protocol):
    provider: str
    name: str
    settings: dict[str, Any]
    data_terms: str  # a link
    context: int  # tokens of input and output together

    def highest(self, request: Request) -> Highest | None:
        """None if it cannot be worked out. Then nothing is sent."""

    def text_of(self, request: Request) -> str:
        """Everything that `reply` would send, except its key."""

    def reply(self, request: Request, seconds: float) -> Reply:
        """One call without a retry of its own. It raises one of the two errors above."""


type Wait = Callable[[float], None]


def last_check(model: Model, request: Request, hider: Hider) -> None:
    """Of the complete text, just before it is sent (docs/SECURITY.md section 4.4)."""
    for text in texts_of(request.messages):
        hider.second_check(text)
    hider.second_check(model.text_of(request))


def check_fixed_text(model: Model, hider: Hider) -> None:
    """Nothing can be hidden in what every call has in it, so it must hold no known value."""
    request = Request(instructions(), tuple(map(tool_of, described(TOOLS))), ())
    about = [model.provider, model.name, model.settings]
    try:
        hider.second_check(json.dumps(about))
        hider.second_check(model.text_of(request))
    except SecretFound:
        raise UnsafeValue(
            "A credential, an ID or a value in `hidden_values` is also a word that whodiffit sends "
            "to the AI model in every call. Use a different test value, or add --no-ai to search "
            "without AI."
        ) from None


def instructions() -> str:
    return files("whodiffit.agent").joinpath("instructions", INSTRUCTIONS).read_text("utf-8")


def tool_of(listed: types.Tool) -> Tool:
    return Tool(listed.name, listed.description or "", listed.input_schema)


def wait_to_ask_again(problem: TemporaryError, failed: int, limits: Limits, wait: Wait) -> None:
    """As long as the provider says, or else longer each time. `LimitReached` if it is too long."""
    seconds = FIRST_WAIT * 2 ** (failed - 1) if problem.wait is None else problem.wait
    limits.check_time(seconds + LONGEST_CALL)
    wait(seconds)


# --- The loop


class CannotGoOn(Exception):
    """The investigation must end. The message is safe to show and to save."""


@dataclass(frozen=True)
class Received:
    """A reply that was paid for, and is not saved yet."""

    row: int
    raw: Reply  # only for the tools
    hidden: Reply  # what is saved and sent back
    cost: int
    was_too_expensive: bool


class Loop:
    """The investigation of one case by the agent."""

    def __init__(
        self,
        tools: Tools,
        model: Model,
        limits: Limits,
        database: Database,
        case_id: int,
        wait: Wait,
    ):
        self._tools = tools
        self._model = model
        self._limits = limits
        self._database = database
        self._case_id = case_id
        self._wait = wait
        self._hider = database.hider
        self._instructions = instructions()
        self._messages: list[Told | Reply] = []  # it is only added to
        self._offered: tuple[Tool, ...] = ()

    def run(self) -> None:
        """Until the investigation has ended, and then the closing note if there may be one."""
        first = self._tools.first_message()
        self._insert(
            "start",
            {
                "provider": self._model.provider,
                "model": self._model.name,
                "settings": self._model.settings,
                "first_message": json.loads(first),
            },
            instructions_file=self._hider.hide(INSTRUCTIONS),
        )
        self._messages.append(Told(first))
        try:
            has_a_note = self._investigate()
        except (CannotGoOn, LimitReached) as problem:
            self._tools.stop(str(problem))
            return
        if not has_a_note and not self._tools.limit_reached:
            self._ask_for_the_note()

    def _investigate(self) -> bool:
        """True if the agent stopped by itself. Its last reply is then the closing note."""
        listed = self._over_mcp(lambda client: client.list_tools()).tools
        self._offered = tuple(map(tool_of, listed))
        failed, is_reminded = 0, False
        last_words = None  # the reply that got a reminder, until the next one comes
        while self._tools.ended is None:
            try:
                received = self._next_reply()
            except LimitReached:
                if last_words is None:
                    raise
                self._save_reply(last_words, is_note=True)
                self._tools.end("The agent has stopped.")
                return True
            last_words = None
            reply = received.hidden
            wants_to_stop = reply.is_complete and not reply.calls
            is_note = wants_to_stop and is_reminded and not received.was_too_expensive
            self._save_reply(received, is_note)
            if received.was_too_expensive:
                raise CannotGoOn(COST_TOO_HIGH)
            if is_note:
                self._tools.end("The agent has stopped.")
                return True
            if self._limits.seconds_left() <= 0:
                raise CannotGoOn(TIME_IS_OVER)
            if wants_to_stop:
                failed, is_reminded, last_words = 0, True, received
                self._tell(self._tools.say({"reminder": REMINDER}))
            elif reply.is_complete and self._run_first_tool(received):
                failed = 0
            else:
                failed += 1
                if not reply.is_complete:
                    self._refuse_all(reply)
            if failed == MOST_FAILED:
                raise CannotGoOn(REPLIES_FAILED)
        return False

    def _ask_for_the_note(self) -> None:
        """One call and no retry. Without a note, the report is still complete."""
        try:
            received = self._call(())
        except CannotGoOn, LimitReached, TemporaryError, ProviderFailed:
            return
        reply = received.hidden
        if reply.calls:
            problem = COST_TOO_HIGH if received.was_too_expensive else NOT_A_NOTE
            content = {"problem": problem, "usage": reply.usage, "stop": reply.stop}
            self._update(received.row, content, received.cost)
        else:
            self._save_reply(received, is_note=reply.is_complete)

    # --- AI calls

    def _next_reply(self) -> Received:
        status = None
        for failed in range(1, MOST_ERRORS + 1):
            try:
                return self._call(self._offered)
            except TemporaryError as problem:
                status = problem.status  # the next try is a new step, with its own reservation
                if failed < MOST_ERRORS:
                    wait_to_ask_again(problem, failed, self._limits, self._wait)
            except ProviderFailed as problem:
                status = problem.status
                break
        answered = "" if status is None else f" Its last answer had the HTTP status {status}."
        raise CannotGoOn(PROVIDER_FAILED + answered)

    def _call(self, offered: tuple[Tool, ...]) -> Received:
        before = () if offered else self._offered
        request = Request(self._instructions, offered, tuple(self._messages), offered_before=before)
        highest = self._model.highest(request)
        if highest is None:
            raise CannotGoOn(NO_HIGHEST_COST)
        if highest.input_tokens + request.most_output > self._model.context:
            raise CannotGoOn(TOO_LONG)
        last_check(self._model, request, self._hider)
        row = self._limits.reserve_ai_call(highest.cost, LONGEST_CALL)  # `LimitReached` if not
        try:
            raw = self._model.reply(request, LONGEST_CALL)
        except (TemporaryError, ProviderFailed) as problem:
            # Nobody knows what it cost, so the whole reservation counts as spent.
            self._update(row, {"problem": PROVIDER_ERROR, "status": problem.status})
            raise
        cost = highest.cost if raw.cost is None else raw.cost
        if cost > highest.cost:  # first, because the reply could have something that stops the case
            self._update(row, {"problem": COST_TOO_HIGH}, cost)
        return Received(row, raw, self._hidden(raw), cost, cost > highest.cost)

    def _hidden(self, raw: Reply) -> Reply:
        """The reply as the conversation keeps it. The names in it stay names."""
        hide = self._hider.hide_ai
        calls = [
            Call(each.id, whole(hide(each.name).text), self._hidden_arguments(each.arguments))
            for each in raw.calls
        ]
        text = whole(hide(raw.text).text)
        return replace(raw, text=text, calls=tuple(calls))

    def _hidden_arguments(self, arguments: Any) -> Any:
        if is_nested_deeper(arguments, MOST_LEVELS):
            return None  # so no tool accepts it
        return whole(json.loads(self._hider.hide_ai_json(arguments).text))

    # --- Tools

    def _run_first_tool(self, received: Received) -> bool:
        """Only the first call can ever run. False if it was refused."""
        first, *others = received.hidden.calls
        wanted = received.raw.calls[0]
        # Something that is no JSON object has no `why`, which every tool needs.
        arguments = whole(wanted.arguments) if isinstance(first.arguments, dict) else {}
        name = whole(wanted.name)
        answer = self._over_mcp(lambda client: client.call_tool(name, arguments))
        (part,) = answer.content
        self._answer([(first, part.text), *((each, self._not_run()) for each in others)])
        return not answer.is_error

    def _not_run(self) -> str:
        return self._tools.say({"error": ONE_AT_A_TIME})

    def _refuse_all(self, reply: Reply) -> None:
        text = self._tools.say({"error": NOT_COMPLETE})
        if reply.calls:
            self._answer([(each, text) for each in reply.calls])
        else:
            self._tell(text)

    def _answer(self, answers: list[tuple[Call, str]]) -> None:
        """Every call gets an answer, in the same order."""
        shown = [{"tool": call.name, "result": json.loads(text)} for call, text in answers]
        self._insert("result", {"answers": shown})
        self._messages.append(Told(answers=tuple((call.id, text) for call, text in answers)))

    def _tell(self, text: str) -> None:
        self._insert("result", {"message": json.loads(text)})
        self._messages.append(Told(text))

    def _over_mcp[T](self, ask: Callable[[Client], Awaitable[T]]) -> T:
        """Not with `runner.run`, because Ctrl-C would then not stop a tool that waits."""
        ctrl_c = CtrlC()

        async def session() -> T:
            server = server_of(self._tools, ctrl_c.stops_this)
            async with Client(server, raise_exceptions=True) as client:
                return await ask(client)

        try:
            with ctrl_c.waits(), Runner() as runner:
                return runner.get_loop().run_until_complete(session())
        except (BaseExceptionGroup, MCPError) as problem:
            raise what_went_wrong(problem) from None

    # --- What is saved. All text in it is hidden already.

    def _save_reply(self, received: Received, is_note: bool) -> None:
        reply = received.hidden
        text, words_left_out = first_words(reply.text) if is_note else (reply.text, 0)
        content = {
            "text": text,
            "calls": [{"tool": each.name, "arguments": each.arguments} for each in reply.calls],
            "is_complete": reply.is_complete,
            "stop": reply.stop,
            "usage": reply.usage,
            "is_closing_note": is_note,
            "words_left_out": words_left_out,
        }
        if received.was_too_expensive:
            content["problem"] = COST_TOO_HIGH
        self._update(received.row, content, received.cost)
        self._messages.append(reply)

    def _update(self, row: int, content: dict[str, Any], cost: int | None = None) -> None:
        values = {} if cost is None else {"cost": cost}
        self._database.update("steps", row, content_json=Hidden(json.dumps(content)), **values)

    def _insert(self, kind: str, content: dict[str, Any], **more: Hidden) -> None:
        self._database.insert(
            "steps",
            case_id=self._case_id,
            number=self._database.next_number("steps", "number", self._case_id),
            kind=kind,
            content_json=Hidden(json.dumps(content)),
            **more,
        )


class CtrlC:
    """Stops a tool at once. The MCP library finishes first, because stopping it can hang.

    That takes milliseconds. If it does not finish, pressing Ctrl-C again stops it.
    """

    def __init__(self) -> None:
        self._is_pressed = False
        self._is_in_a_tool = False

    def _on_ctrl_c(self, *_: Any) -> None:
        stops_now = self._is_in_a_tool or self._is_pressed
        self._is_pressed = True
        if stops_now:
            raise KeyboardInterrupt

    @contextmanager
    def waits(self) -> Iterator[None]:
        before = signal(SIGINT, self._on_ctrl_c)
        try:
            yield
        finally:
            signal(SIGINT, before)
        if self._is_pressed:
            raise KeyboardInterrupt

    @contextmanager
    def stops_this(self) -> Iterator[None]:
        self._is_in_a_tool = True
        try:
            if self._is_pressed:
                raise KeyboardInterrupt
            yield
        finally:
            self._is_in_a_tool = False


def texts_of(messages: Iterable[Told | Reply]) -> Iterator[str]:
    for message in messages:
        if isinstance(message, Reply):
            yield message.text
            for call in message.calls:
                # Only the provider can choose the ID, so a secret in it cannot be hidden.
                yield from (call.id, call.name, json.dumps(call.arguments, ensure_ascii=False))
        else:
            yield message.text or ""
            yield from (text for _, text in message.answers)


def is_nested_deeper(value: Any, levels: int) -> bool:
    if not isinstance(value, dict | list):
        return False
    inside = value.values() if isinstance(value, dict) else value
    return levels == 0 or any(is_nested_deeper(each, levels - 1) for each in inside)


def whole(value: Any) -> Any:
    """The same text or JSON, with a `?` for each half of a character. It cannot be sent."""
    return json.loads(json.dumps(value, ensure_ascii=False).encode("utf-8", "replace"))


def first_words(text: str) -> tuple[str, int]:
    """The closing note, and how many words are over its limit."""
    start = re.match(rf"\s*(?:\S+\s+){{{MOST_WORDS}}}(?=\S)", text)
    return (text, 0) if start is None else (start[0].rstrip(), len(text[start.end() :].split()))


def what_went_wrong(problem: BaseException) -> BaseException:
    """The error of the tool itself. The protocol wraps it, once for each of its tasks."""
    if isinstance(problem, BaseExceptionGroup):
        return what_went_wrong(problem.exceptions[0])
    if isinstance(problem, MCPError) and problem.__cause__ is not None:
        return what_went_wrong(problem.__cause__)
    return problem

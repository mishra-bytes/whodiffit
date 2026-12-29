"""The only file that talks to the AI provider (docs/INVESTIGATOR.md sections 8.1 and 9).

It uses the Messages API of Anthropic: one plain call at a time, without tools that run at the
provider and without another model as a replacement. Text is stored for reuse for five minutes only.
"""

import json
import re
import tomllib
from collections.abc import Callable
from datetime import date
from importlib.resources import files
from itertools import takewhile
from typing import Annotated, Any, Literal, Self

import httpcore2
import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from whodiffit.agent.loop import (
    Call,
    Highest,
    ProviderFailed,
    Reply,
    Request,
    TemporaryError,
    Told,
)
from whodiffit.limits import elapsed

HOST, PORT = "api.anthropic.com", 443  # nothing else may be reached
ADDRESS = f"https://{HOST}/v1/messages"
API_VERSION = "2026-10-21"
MODEL = "claude-haiku-5-5"
KEY_NAME = "ANTHROPIC_API_KEY"

# Only these errors can go away by themselves. Everything else is final.
TEMPORARY = {408, 409, 429, 500, 502, 503, 504, 529}
SPENDING_LIMIT = "enforced_spend_limit_reached"  # also a 429, but it stays

CALL_ID = re.compile(r"[a-zA-Z0-9_-]+")
LONGEST_NAME = 200  # of a tool
REASONING = ("thinking", "redacted_thinking")
KNOWN_STOPS = {
    "end_turn", "tool_use", "max_tokens", "stop_sequence", "pause_turn", "refusal",
    "model_context_window_exceeded",
}  # fmt: skip
KNOWN_REFUSALS = {
    "cyber", "cryptanalysis", "bio", "frontier_llm", "reasoning_extraction", "general_harms",
}  # fmt: skip

type Network = Callable[[float], httpcore2.NetworkBackend]  # for one call, until this moment


class CannotUseModel(Exception):
    """The message is safe to show. It never contains the key."""


# --- Prices. All money is in millionths of a US dollar.

type Whole = Annotated[int, Field(strict=True, gt=0)]


class Step(BaseModel):
    """The prices of a million tokens, for a call with this much input."""

    model_config = ConfigDict(extra="forbid")

    up_to: Whole
    input: Whole
    stored_5_minutes: Whole
    stored_1_hour: Whole
    reused: Whole
    output: Whole


class Prices(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checked: Annotated[date, Field(strict=True)]
    context: Whole
    input_is_counted_as: Literal["the model's largest possible input"]
    pages: dict[str, Annotated[str, Field(pattern=r"^https://platform\.claude\.com/docs/")]]
    steps: Annotated[list[Step], Field(min_length=1)]

    @model_validator(mode="after")
    def covers_every_size(self) -> Self:
        sizes = [step.up_to for step in self.steps]
        if sizes != sorted(set(sizes)) or sizes[-1] != self.context:
            raise ValueError("the steps must be in order and end at the context")
        if not {"context", "larger_requests_are_refused", "prices"} <= self.pages.keys():
            raise ValueError("a page is missing")
        return self


def read_prices(text: str, model: str) -> Prices:
    try:
        return Prices.model_validate(tomllib.loads(text)[model])
    except KeyError:
        raise CannotUseModel(f"There are no prices for the AI model {model}.") from None
    except tomllib.TOMLDecodeError, ValidationError:
        raise CannotUseModel(f"The prices of the AI model {model} cannot be used.") from None


def rounded_up(price: int) -> int:
    """From tokens times the price of a million tokens. A part of a millionth counts as one."""
    return -(-price // 1_000_000)


# --- What the provider returns

type Count = Annotated[int, Field(strict=True, ge=0)]


class Stored(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ephemeral_5m_input_tokens: Count = 0
    ephemeral_1h_input_tokens: Count = 0


class Usage(BaseModel):
    """The real token counts. Something that is not here could cost money that nobody counted."""

    model_config = ConfigDict(extra="allow")

    input_tokens: Count
    output_tokens: Count  # with the hidden reasoning
    cache_creation_input_tokens: Count | None = None
    cache_read_input_tokens: Count | None = None
    cache_creation: Stored | None = None
    output_tokens_details: dict[str, Any] | None = None  # only a part of `output_tokens`
    server_tool_use: dict[str, Any] | None = None
    # Another region, tier or speed has other prices.
    inference_geo: Literal["global"] | None = None
    service_tier: Literal["standard"] | None = None
    speed: Literal["standard"] | None = None
    iterations: list[dict[str, Any]] | None = None

    @model_validator(mode="after")
    def has_only_known_charges(self) -> Self:
        if any(self.model_extra.values()) or any((self.server_tool_use or {}).values()):
            raise ValueError("an unknown charge")
        parts = self.cache_creation
        if parts is not None and (self.cache_creation_input_tokens or 0) != (
            parts.ephemeral_5m_input_tokens + parts.ephemeral_1h_input_tokens
        ):
            raise ValueError("the counts do not fit together")
        counts = self.counts()
        if sum(counts.values()) == counts["output"]:
            raise ValueError("no call is without input")
        for each in self.iterations or []:  # the same counts once more, if there was only one
            again = Usage.model_validate({k: v for k, v in each.items() if k != "type"})
            if each.get("type") != "message" or again.counts() != counts:
                raise ValueError("more than one call")
        if len(self.iterations or []) > 1:
            raise ValueError("more than one call")
        return self

    def counts(self) -> dict[str, int]:
        """Each token once, under the name of its price."""
        for_an_hour = self.cache_creation.ephemeral_1h_input_tokens if self.cache_creation else 0
        return {
            "input": self.input_tokens,
            # Also if it is not said how long, because every call asks for five minutes.
            "stored_5_minutes": (self.cache_creation_input_tokens or 0) - for_an_hour,
            "stored_1_hour": for_an_hour,
            "reused": self.cache_read_input_tokens or 0,
            "output": self.output_tokens,
        }


class Message(BaseModel):
    type: Literal["message"]
    role: Literal["assistant"]
    model: Literal["claude-haiku-5-5"]  # another one has other prices
    content: list[dict[str, Any]]
    stop_reason: str | None
    stop_details: dict[str, Any] | None = None
    usage: Any = None


# --- The model


class Haiku:
    """Claude Haiku 5.5. `network` decides where a call may connect, and until when."""

    provider = "Anthropic"
    name = MODEL

    def __init__(self, key: str, network: Network, prices: str | None = None):
        if not key:
            raise CannotUseModel(f"The environment variable {KEY_NAME} is not set.")
        if not (key.isascii() and key.isprintable()) or " " in key:
            raise CannotUseModel(f"The value of {KEY_NAME} has a character that cannot be sent.")
        if prices is None:
            prices = files("whodiffit.agent").joinpath("prices.toml").read_text("utf-8")
        self._key = key
        self._network = network
        self._prices = read_prices(prices, MODEL)
        self.context = self._prices.context
        self.data_terms = self._prices.pages["data_terms"]
        self.settings: dict[str, Any] = {
            "api_version": API_VERSION,
            "effort": "medium",
            "reasoning": "adaptive",
            "region": "global",
            "stored_for_reuse": "5 minutes",
            "tier": "standard",
            "input_is_counted_as": self._prices.input_is_counted_as,
            "prices_checked": self._prices.checked.isoformat(),
        }

    def highest(self, request: Request) -> Highest:
        """The money for the largest input that the provider accepts, at the highest price.

        `input_tokens` is only for the check of the size: the bytes that are sent. A token is
        normally at least one byte. If that is ever wrong, the provider refuses the call, and the
        money is still enough.
        """
        steps = self._prices.steps
        most_for_input = max(max(step.input, step.stored_5_minutes) for step in steps)
        most_for_output = max(step.output for step in steps)
        cost = self.context * most_for_input + request.most_output * most_for_output
        return Highest(len(body_of(request)), rounded_up(cost))

    def cost(self, usage: Usage) -> int:
        counts = usage.counts()
        size = sum(counts.values()) - counts["output"]
        steps = self._prices.steps
        step = next((each for each in steps if size <= each.up_to), steps[-1])
        return rounded_up(sum(count * getattr(step, name) for name, count in counts.items()))

    def text_of(self, request: Request) -> str:
        return body_of(request).decode()

    def reply(self, request: Request, seconds: float) -> Reply:
        """One call. The library's own messages are dropped, because the key could be in them."""
        deadline = elapsed() + seconds
        headers = {
            "x-api-key": self._key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }
        try:
            with httpcore2.ConnectionPool(
                ssl_context=httpx2.create_ssl_context(trust_env=False),
                network_backend=self._network(deadline),
                retries=0,
            ) as pool:
                answer = pool.request("POST", ADDRESS, headers=headers, content=body_of(request))
        except (
            httpcore2.NetworkError,
            httpcore2.TimeoutException,
            httpcore2.ProtocolError,
            OSError,
        ):
            raise TemporaryError from None
        except Exception:
            raise ProviderFailed from None
        if elapsed() > deadline:
            raise TemporaryError
        if answer.status != 200:
            raise error_of(answer)
        try:
            message = Message.model_validate_json(answer.content)
        except ValidationError:
            raise ProviderFailed(status=200) from None
        return self._read(message)

    def _read(self, message: Message) -> Reply:
        try:
            usage = Usage.model_validate(message.usage)
        except ValidationError:
            usage = None
        if usage is not None and message.content and usage.output_tokens == 0:
            usage = None  # somebody wrote this
        # Without sure counts, the whole reservation counts as spent.
        paid: dict[str, Any] = (
            {} if usage is None else {"cost": self.cost(usage), "usage": usage.counts()}
        )
        stop = message.stop_reason if message.stop_reason in KNOWN_STOPS else "unknown"
        if stop == "refusal":
            kind = (message.stop_details or {}).get("category")
            named = isinstance(kind, str) and kind in KNOWN_REFUSALS
            # What was written before a refusal is not complete, and must not be used.
            return Reply(is_complete=False, stop=f"refusal ({kind if named else 'other'})", **paid)
        blocks = [known_block(each) for each in message.content]
        known = [each for each in blocks if each is not None]
        text, calls = text_and_calls(known)
        if None in blocks or stop != ("tool_use" if calls else "end_turn"):
            return Reply(text, is_complete=False, stop=stop, **paid)
        return Reply(text, calls, stop=stop, private=known, **paid)


def error_of(answer: httpcore2.Response) -> TemporaryError | ProviderFailed:
    try:
        code = json.loads(answer.content)["error"]["details"]["error_code"]
    except ValueError, KeyError, TypeError, RecursionError:
        code = None
    headers = {name.lower(): value.lower() for name, value in answer.headers}
    advice = {b"true": True, b"false": False}.get(headers.get(b"x-should-retry", b""))
    is_temporary = answer.status in TEMPORARY if advice is None else advice
    if not is_temporary or code == SPENDING_LIMIT:
        return ProviderFailed(status=answer.status)
    seconds = headers.get(b"retry-after", b"")
    return TemporaryError(status=answer.status, wait=float(seconds) if seconds.isdigit() else None)


# --- The form of the messages


def known_block(block: dict[str, Any]) -> dict[str, Any] | None:
    """Only the parts that are sent back. None if the provider would refuse it, or it is new."""
    match block:
        case {"type": "thinking", "thinking": str(text), "signature": str(signature)}:
            return {"type": "thinking", "thinking": text, "signature": signature}
        case {"type": "redacted_thinking", "data": str(data)}:
            return {"type": "redacted_thinking", "data": data}
        case {"type": "text", "text": str(text)}:
            return {"type": "text", "text": text}
        case {"type": "tool_use", "id": str(id), "name": str(name), "input": dict(given)}:
            if CALL_ID.fullmatch(id) and 1 <= len(name) <= LONGEST_NAME:
                return {"type": "tool_use", "id": id, "name": name, "input": given}
    return None


def text_and_calls(blocks: list[dict[str, Any]]) -> tuple[str, tuple[Call, ...]]:
    text = "\n\n".join(each["text"] for each in blocks if each["type"] == "text")
    calls = [each for each in blocks if each["type"] == "tool_use"]
    return text, tuple(Call(each["id"], each["name"], each["input"]) for each in calls)


def body_of(request: Request) -> bytes:
    body: dict[str, Any] = {
        "model": MODEL,
        "max_tokens": request.most_output,  # reasoning and text together
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "medium"},
        "inference_geo": "global",  # otherwise a setting of the account could choose a dearer one
        "service_tier": "standard_only",
        "cache_control": {"type": "ephemeral", "ttl": "5m"},  # `highest` counts on five minutes
        "system": request.instructions,
        "messages": [
            message for each in request.messages if (message := message_of(each))["content"]
        ],
    }
    if tools := request.tools or request.offered_before:
        body["tools"] = [
            {"name": each.name, "description": each.description, "input_schema": each.schema}
            for each in tools
        ]
        # The list stays, because the reasoning so far is only valid together with it.
        body["tool_choice"] = {"type": "auto" if request.tools else "none"}
    return json.dumps(body).encode()


def message_of(message: Told | Reply) -> dict[str, Any]:
    if isinstance(message, Reply):
        return {"role": "assistant", "content": blocks_of(message)}
    if message.answers:
        content = [
            {"type": "tool_result", "tool_use_id": call, "content": text}
            for call, text in message.answers
        ]
    else:
        content = [{"type": "text", "text": message.text}]
    return {"role": "user", "content": content}


def blocks_of(reply: Reply) -> list[dict[str, Any]]:
    """The reply as it came, with its reasoning. If something in it was hidden, the hidden form.

    Reasoning belongs to everything before it. So after a change, only the reasoning at the start
    can stay.
    """
    raw = reply.private or []
    if raw and text_and_calls(raw) == (reply.text, reply.calls):
        return [each for each in raw if each["type"] != "text" or each["text"].strip()]
    blocks = list(takewhile(lambda each: each["type"] in REASONING, raw))
    if reply.text.strip():  # an empty text is refused
        blocks.append({"type": "text", "text": reply.text})
    for call in reply.calls:
        given = call.arguments if isinstance(call.arguments, dict) else {}
        name = call.name[:LONGEST_NAME]  # hiding something can make it longer
        blocks.append({"type": "tool_use", "id": call.id, "name": name, "input": given})
    return blocks

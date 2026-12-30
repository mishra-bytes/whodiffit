"""The AI provider and the cost of a call (docs/INVESTIGATOR.md sections 8.1 and 9).

Nothing here reaches the provider. The replies are saved examples in the form that its documents
describe, and the key is made up.
"""

import json
import tomllib
from base64 import b64encode
from dataclasses import replace
from importlib.resources import files
from types import SimpleNamespace
from typing import Any

import httpcore2
import pytest
from made_up_case import CASE, write_case
from provider_network import (
    KEY,
    TEXT,
    USE,
    USED,
    Network,
    contents,
    error,
    http,
    message,
    use,
)
from scripted_model import COMPARE, ScriptedModel, asks, says
from settings_api import SettingsApi, answer, settings_case
from small_server import SmallServer, make_certificate
from started_case import TOKENS, StartedCase
from table_api import TableApi, with_headers

from evaluation.one_run import a_call_cost_too_much
from evaluation.single_prompt import ask_single_prompt
from whodiffit import cli, investigation
from whodiffit.agent import provider
from whodiffit.agent.loop import (
    COST_TOO_HIGH,
    Call,
    ProviderFailed,
    Reply,
    Request,
    TemporaryError,
    Told,
    Tool,
)
from whodiffit.agent.provider import CannotUseModel, Haiku, blocks_of, body_of
from whodiffit.case import CaseError
from whodiffit.db import CannotStart, open_database
from whodiffit.investigation import ai_model, check_cost_rule, investigate
from whodiffit.limits import elapsed
from whodiffit.redact import Known, SecretFound, UnsafeValue
from whodiffit.runner.guard import Refused
from whodiffit.runner.http import TooLarge, TooSlow

NOWHERE = "http://127.0.0.1:9"
PRICES = files("whodiffit.agent").joinpath("prices.toml").read_text("utf-8")
TOOL = Tool("compare_setups", "Lists the differences.", {"type": "object"})
ASKED = Request("Find the cause.", (TOOL,), (Told("Start."),))
THINKING = {"type": "thinking", "thinking": "", "signature": "PRIVATE-AMBER-781"}
# The window at the highest price for input, which is storing it for five minutes, and 8,000 tokens
# at the highest price for output: $0.645.
MOST = 645_000


def answer_to(answer: Any, request: Request = ASKED) -> Reply:
    return Haiku(KEY, Network(answer)).reply(request, 180)


def changed(*pairs: tuple[str, str]) -> str:
    text = PRICES
    for old, new in pairs:
        assert old in text
        text = text.replace(old, new, 1)
    return text


# --- The highest cost


@pytest.mark.covers("IN-26", "IN-27")
def test_the_highest_cost_is_the_whole_window_and_the_whole_reply():
    haiku = Haiku(KEY, Network())
    highest = haiku.highest(ASKED)
    assert highest.cost == MOST == 1_000_000 * 5 // 8 + 8_000 * 5 // 2
    larger = Request("x" * 50_000, (TOOL,), ASKED.messages)
    assert haiku.highest(larger).cost == MOST  # it does not depend on an estimate
    assert highest.input_tokens == len(body_of(ASKED))
    assert haiku.context == 1_000_000


@pytest.mark.covers("IN-26")
@pytest.mark.parametrize(
    "prices",
    [
        "",
        PRICES.replace("claude-haiku-5-5", "claude-other"),
        *(
            changed(("input = 100_000", f"input = {bad}"))
            for bad in ("nan", "inf", "-1", "0", "true", '"cheap"', "0.5")
        ),
        changed(("output = 500_000\n", "")),
        changed(("stored_1_hour = 200_000\n", "")),
        changed(("up_to = 1_000_000", "up_to = 900_000")),
        changed(("up_to = 100_000", "up_to = 1_000_000")),
        changed(("checked = 2026-12-29\n", "")),
        changed(("context = 1_000_000 # tokens", "# tokens")),
        changed(("larger_requests_are_refused", "something_else")),
        changed(("https://platform.claude.com/docs/en/about", "https://elsewhere.test/about")),
        changed(("the model's largest possible input", "an estimate")),
        changed(("reused = 10_000", "reused = 10_000\nper_call = 5")),
        "not [ toml",
    ],
)
def test_a_model_without_complete_prices_is_refused(prices):
    with pytest.raises(CannotUseModel) as refused:
        Haiku(KEY, Network(), prices)
    assert refused.value.__cause__ is None and KEY not in str(refused.value)


@pytest.mark.covers("IN-26")
def test_the_price_file_names_its_date_and_an_official_page_for_each_fact():
    known = tomllib.loads(PRICES)["claude-haiku-5-5"]
    assert {
        "context",
        "larger_requests_are_refused",
        "prices",
        "output_limit_includes_reasoning",
    } <= (known["pages"].keys())
    assert Haiku(KEY, Network()).settings["prices_checked"] == known["checked"].isoformat()


# --- The real cost


@pytest.mark.covers("IN-27")
@pytest.mark.parametrize(
    ("usage", "cost"),
    [
        ({"input_tokens": 2_000, "output_tokens": 200}, 300),
        ({"input_tokens": 100_000, "output_tokens": 8_000}, 14_000),
        ({"input_tokens": 100_001, "output_tokens": 8_000}, 70_001),  # 70,000.5
        ({"input_tokens": 1, "output_tokens": 1}, 1),  # 0.6
        # 1,000 and 100 and 125 and 400 and 100. The reasoning is part of the output.
        (
            {
                "input_tokens": 10_000,
                "cache_read_input_tokens": 10_000,
                "cache_creation_input_tokens": 3_000,
                "cache_creation": {
                    "ephemeral_5m_input_tokens": 1_000,
                    "ephemeral_1h_input_tokens": 2_000,
                },
                "output_tokens": 200,
                "output_tokens_details": {"thinking_tokens": 150},
            },
            1_725,
        ),
        # Text that is reused counts for the size too.
        ({"input_tokens": 1, "cache_read_input_tokens": 100_000, "output_tokens": 1}, 5_003),
        # Five minutes is what was asked for, so it counts if the answer does not say how long.
        ({"input_tokens": 0, "cache_creation_input_tokens": 1_000, "output_tokens": 1}, 126),
        ({"input_tokens": 2, "cache_creation_input_tokens": 650_000, "output_tokens": 2}, 406_256),
        ({"input_tokens": 1_000_000, "output_tokens": 8_000}, 520_000),
    ],
)
def test_the_real_cost_has_every_token_once_at_its_own_price(usage, cost):
    known = {"inference_geo": "global", "service_tier": "standard", "speed": None}
    reply = answer_to(message(TEXT, usage=usage | known | {"server_tool_use": None}))
    assert reply.cost == cost and reply.is_complete
    assert reply.usage["output"] == usage["output_tokens"]


COUNTS = {
    "input_tokens": 8, "output_tokens": 5, "cache_read_input_tokens": 0,
    "cache_creation_input_tokens": 5_120,
    "cache_creation": {"ephemeral_5m_input_tokens": 5_120, "ephemeral_1h_input_tokens": 0},
}  # fmt: skip


def test_counts_that_are_only_said_twice_are_sure():
    """The documents show this form for a plain call."""
    reply = answer_to(message(TEXT, usage=COUNTS | {"iterations": [COUNTS | {"type": "message"}]}))
    assert reply.cost == 644  # 0.8 and 640 and 2.5


@pytest.mark.covers("IN-29")
@pytest.mark.parametrize(
    "usage",
    [
        None,
        {},
        {"input_tokens": 5},
        *(
            {"input_tokens": bad, "output_tokens": 5}
            for bad in (None, -1, True, "5", 1.5, float("nan"))
        ),
        USED | {"inference_geo": "us"},
        USED | {"service_tier": "priority"},
        USED | {"speed": "fast"},
        USED | {"server_tool_use": {"web_search_requests": 1}},
        USED | {"some_new_tokens": 7},
        USED | {"cache_creation": {"ephemeral_5m_input_tokens": 9}},
        USED | {"cache_creation": {"ephemeral_1h_input_tokens": 9}},
        USED | {"cache_creation_input_tokens": 9, "cache_creation": {}},
        USED
        | {
            "cache_creation_input_tokens": 9,
            "cache_creation": {"ephemeral_5m_input_tokens": 9, "ephemeral_1h_input_tokens": 5},
        },
        USED
        | {
            "cache_creation_input_tokens": 9,
            "cache_creation": {"ephemeral_5m_input_tokens": 9, "ephemeral_1d_input_tokens": 5},
        },
        COUNTS | {"iterations": [COUNTS | {"type": "compaction"}]},
        COUNTS | {"iterations": [COUNTS | {"type": "message"}] * 2},
        COUNTS | {"iterations": [COUNTS | {"type": "message", "output_tokens": 6}]},
        COUNTS | {"iterations": [COUNTS | {"type": "message", "some_new_tokens": 6}]},
        COUNTS | {"iterations": {"type": "message"}},
        {"input_tokens": 0, "output_tokens": 5},
        {"input_tokens": 5, "output_tokens": 0},  # but there is a text
    ],
)
def test_a_cost_that_is_not_sure_is_no_cost(usage):
    """Then the loop counts the whole reservation."""
    reply = answer_to(message(TEXT, usage=usage))
    assert (reply.cost, reply.usage, reply.is_complete) == (None, {}, True)


# --- What is sent


@pytest.mark.covers("IN-29")
def test_the_key_and_the_request_go_only_to_the_fixed_address():
    network = Network(message(TEXT))
    Haiku(KEY, network).reply(ASKED, 180)
    head, body = network.request()
    assert network.calls == [("api.anthropic.com", 443)]
    assert head.startswith("POST /v1/messages HTTP/1.1\r\n")
    assert head.count(KEY) == 1 and f"x-api-key: {KEY}" in head
    assert "anthropic-version: 2026-10-21" in head and "beta" not in head
    assert KEY not in json.dumps(body)
    assert 179 < network.deadline - elapsed() < 180.1
    assert body == {
        "model": "claude-haiku-5-5",
        "max_tokens": 8_000,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "medium"},
        "inference_geo": "global",
        "service_tier": "standard_only",
        "cache_control": {"type": "ephemeral", "ttl": "5m"},
        "system": "Find the cause.",
        "messages": [{"role": "user", "content": [{"type": "text", "text": "Start."}]}],
        "tools": [
            {
                "name": "compare_setups",
                "description": "Lists the differences.",
                "input_schema": {"type": "object"},
            }
        ],
        "tool_choice": {"type": "auto"},
    }


def test_a_reply_goes_back_unchanged_with_its_reasoning():
    reply = answer_to(message(THINKING, TEXT, THINKING, USE))
    assert (reply.text, reply.calls) == (
        "I look first.",
        (Call("toolu_1", "compare_setups", {"why": "Look"}),),
    )
    assert "PRIVATE-AMBER-781" not in repr(reply)
    later = Request("i", (TOOL,), (Told("Start."), reply, Told(answers=(("toolu_1", "{}"),))))
    messages = json.loads(body_of(later))["messages"]
    assert messages[1] == {"role": "assistant", "content": [THINKING, TEXT, THINKING, USE]}
    result = {"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}
    assert messages[2] == {"role": "user", "content": [result]}


def test_after_something_was_hidden_only_the_first_reasoning_goes_back():
    reply = answer_to(message(THINKING, TEXT, THINKING, USE))
    hidden = replace(reply, text="[HIDDEN_1]", calls=(replace(reply.calls[0], arguments=None),))
    content = json.loads(body_of(Request("i", (), (Told("x"), hidden))))["messages"][1]["content"]
    assert content == [THINKING, {"type": "text", "text": "[HIDDEN_1]"}, USE | {"input": {}}]


def test_a_reply_without_anything_in_it_is_left_out():
    empty = answer_to(message())
    assert empty.is_complete and (empty.text, empty.calls) == ("", ())
    messages = json.loads(body_of(Request("i", (), (Told("a"), empty, Told("b")))))["messages"]
    assert [each["role"] for each in messages] == ["user", "user"]


def test_the_closing_call_keeps_the_list_of_tools_and_allows_none():
    closing = Request("i", (), (Told("x"),), offered_before=(TOOL,))
    body = json.loads(body_of(closing))
    assert body["tool_choice"] == {"type": "none"}
    assert body["tools"] == json.loads(body_of(ASKED))["tools"]
    assert "tools" not in json.loads(body_of(Request("i", (), (Told("x"),))))


# --- What comes back


@pytest.mark.parametrize(
    ("content", "stop"),
    [
        ([TEXT, USE], "max_tokens"),
        ([TEXT, USE], "model_context_window_exceeded"),
        ([TEXT, USE], "pause_turn"),
        ([TEXT, USE], "stop_sequence"),
        ([TEXT, USE], "end_turn"),
        ([TEXT], "tool_use"),
        ([TEXT, USE], "phase_9"),
        ([TEXT, USE, {"type": "future_action"}], "tool_use"),
        ([TEXT, USE | {"input": "half"}], "tool_use"),
        ([TEXT, {"type": "text"}], "end_turn"),
    ],
)
def test_only_a_reply_that_is_surely_complete_counts_as_complete(content, stop):
    reply = answer_to(message(*content, stop=stop))
    assert not reply.is_complete and reply.calls == () and reply.private is None
    assert (reply.cost, reply.text) == (300, "I look first.")
    assert reply.stop == ("unknown" if stop == "phase_9" else stop)


@pytest.mark.parametrize(
    "block",
    [
        USE | {"id": "toolu 1"}, USE | {"id": ""}, USE | {"id": "toolu_1\n"}, USE | {"name": ""},
        USE | {"name": "x" * 201}, {"type": "thinking"}, {"type": "thinking", "thinking": ""},
        THINKING | {"signature": None}, {"type": "redacted_thinking", "data": None},
    ],
)  # fmt: skip
def test_a_reply_with_a_part_in_a_wrong_form_runs_nothing(block):
    """The provider would refuse it when it is sent back."""
    reply = answer_to(message(block, USE | {"id": "toolu_2"}))
    assert not reply.is_complete and reply.calls == () and reply.private is None


def test_only_known_fields_of_the_reasoning_go_back():
    odd = THINKING | {"cache_control": {"type": "ephemeral", "ttl": "1h"}}
    assert answer_to(message(odd, TEXT)).private == [THINKING, TEXT]


def test_a_name_that_got_longer_when_something_was_hidden_can_still_be_sent():
    call = Call("toolu_1", "x" * 194 + "[HIDDEN_1]", {})
    (block,) = blocks_of(Reply(calls=(call,)))
    assert block["name"] == ("x" * 194 + "[HIDDEN_1]")[:200]


@pytest.mark.parametrize(
    ("details", "stop"),
    [
        ({"type": "refusal", "category": "cyber", "explanation": "RAW"}, "refusal (cyber)"),
        ({"type": "refusal", "category": None}, "refusal (other)"),
        ({"type": "refusal", "category": "<b>new</b>"}, "refusal (other)"),
        ({"type": "refusal", "category": ["bio"]}, "refusal (other)"),
        (None, "refusal (other)"),
    ],
)
def test_nothing_of_a_refused_reply_is_used(details, stop):
    reply = answer_to(message(TEXT, USE, stop="refusal", stop_details=details))
    assert (reply.stop, reply.is_complete, reply.text, reply.calls) == (stop, False, "", ())
    assert reply.cost == 300


@pytest.mark.covers("IN-29")
@pytest.mark.parametrize(
    ("answer", "kind", "status"),
    [
        *((error(status), TemporaryError, status) for status in (408, 429, 500, 503, 504, 529)),
        *((error(status), ProviderFailed, status) for status in (400, 401, 402, 403, 404, 413)),
        (error(429, details={"error_code": "enforced_spend_limit_reached"}), ProviderFailed, 429),
        (error(429, details={"error_code": "something_new"}), TemporaryError, 429),
        (error(529, "x", "x-should-retry: false"), ProviderFailed, 529),
        (error(400, "x", "x-should-retry: true"), TemporaryError, 400),
        (error(302, "x", "location: https://evil.test/"), ProviderFailed, 302),
        (http(b"", 500), TemporaryError, 500),
        (http(b""), ProviderFailed, 200),
        (http(b"[" * 5_000), ProviderFailed, 200),
        (http({"type": "error"}), ProviderFailed, 200),
        (message(TEXT, model="claude-opus-5-6"), ProviderFailed, 200),
        (b"no http at all\r\n\r\n", TemporaryError, None),
        (httpcore2.ConnectError(f"RAW {KEY}"), TemporaryError, None),
        (ConnectionResetError(f"RAW {KEY}"), TemporaryError, None),
        (TooSlow(), TemporaryError, None),
        (TooLarge(), ProviderFailed, None),
        (RuntimeError(f"RAW {KEY}"), ProviderFailed, None),
    ],
)
def test_an_error_says_only_if_it_can_go_away(answer, kind, status):
    network = Network(answer)
    with pytest.raises(kind) as problem:
        Haiku(KEY, network).reply(ASKED, 180)
    assert problem.value.status == status and str(problem.value) == ""
    assert len(network.calls) == 1  # no retry, and no other address


@pytest.mark.parametrize(
    ("header", "seconds"),
    [("Retry-After: 60", 60), ("retry-after: 0", 0), ("retry-after: soon", None),
     ("retry-after: -5", None), ("retry-after: 1e999", None), ("x: y", None)],
)  # fmt: skip
def test_an_error_says_how_long_to_wait(header, seconds):
    with pytest.raises(TemporaryError) as problem:
        answer_to(error(429, "rate_limit_error", header))
    assert problem.value.wait == seconds


@pytest.mark.covers("IN-29")
def test_a_reply_that_is_too_late_is_not_used():
    with pytest.raises(TemporaryError):
        Haiku(KEY, Network(message(TEXT))).reply(ASKED, -1)


@pytest.mark.parametrize("key", ["", "two words", "new\nline", "é-key-letters"])
def test_a_key_that_cannot_be_sent_is_refused_without_showing_it(key):
    with pytest.raises(CannotUseModel) as refused:
        Haiku(key, Network())
    assert not key or key not in str(refused.value)


# --- Together with the rest of the program


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


def made_case(tmp_path, database, sleep: Any = lambda seconds: None) -> StartedCase:
    made = with_headers("a", "b")
    started = StartedCase(tmp_path / "case", database, NOWHERE, sleep=sleep, **made)
    TableApi(started, lambda bad: "target failure" if "a" in bad else "pass")
    return started


def run(tmp_path, database, *answers: Any) -> tuple[StartedCase, Network]:
    """A whole case with the real adapter. Only the connection is a stand-in."""
    started, network = made_case(tmp_path, database), Network(*answers)
    investigate(started.started, database, print, started.answer, Haiku(KEY, network))
    return started, network


def ask(started: StartedCase, model: Any, version: int) -> None:
    """The single prompt (1) or the agent (3)."""
    if version == 1:
        started.runner.check_start()
        ask_single_prompt(started.started, started.database, model, "case")
    else:
        investigate(started.started, started.database, print, started.answer, model)


def replies(database) -> list[tuple[int, dict[str, Any]]]:
    rows = database.select("steps", kind="reply")
    return [(row["cost"], json.loads(row["content_json"].text)) for row in rows]


@pytest.mark.covers("IN-27", "IN-29")
def test_an_error_costs_the_reservation_and_the_next_call_must_still_fit(tmp_path, database):
    good, bad = message(THINKING, TEXT, USE), error(529)
    _, network = run(tmp_path, database, good, bad, bad, good, bad, good)
    assert len(network.calls) == 5  # $1.9356 is spent, so one more call could cost too much
    assert [cost for cost, _ in replies(database)] == [300, MOST, MOST, 300, MOST]
    assert replies(database)[1][1]["status"] == 529
    (case,) = database.select("cases")
    assert "spending limit" in case["stop_reason"]


@pytest.mark.covers("IN-28")
def test_a_call_that_might_not_fit_in_the_window_is_not_made(tmp_path, database):
    def calls(name: str, context: int) -> Network:
        network = Network(message(USE), message(TEXT, stop="max_tokens"), error(401))
        haiku = Haiku(KEY, network)
        haiku.context = context
        (tmp_path / name).mkdir()
        started = made_case(tmp_path / name, database)
        investigate(started.started, database, print, started.answer, haiku)
        return network

    def size(network: Network) -> int:
        return len(json.dumps(network.request(1)[1]).encode())

    second = size(calls("large", 1_000_000))
    fits = second + 8_000  # a reply can have 8,000 tokens
    assert size(calls("exact", fits)) == second
    assert len(calls("too-small", fits - 1).calls) == 1
    *_, last = database.select("cases")
    assert "too long for the AI model" in last["stop_reason"]


@pytest.mark.covers("IN-29")
def test_a_wrong_key_ends_the_investigation_and_the_reason_is_shown(tmp_path, database, capsys):
    started, network = run(tmp_path, database, error(401, "authentication_error"))
    (report,) = database.select("reports")
    assert len(network.calls) == 1 and "HTTP status 401" in report["markdown"].text
    assert KEY not in started.everything_saved() and "RAW" not in started.everything_saved()
    assert KEY not in capsys.readouterr().out


def test_a_refusal_is_saved_and_the_next_call_has_nothing_of_it(tmp_path, database):
    refused = message(TEXT, USE, stop="refusal", stop_details={"category": "cyber"})
    _, network = run(tmp_path, database, refused, message(TEXT), message(TEXT))
    assert replies(database)[0][1]["stop"] == "refusal (cyber)"
    messages = network.request(1)[1]["messages"]
    assert [each["role"] for each in messages] == ["user", "user"]
    assert "I look first." not in json.dumps(messages)


def test_the_reasoning_is_sent_back_and_never_saved(tmp_path, database):
    started, network = run(
        tmp_path, database, message(THINKING, TEXT, USE), message(TEXT), message(TEXT)
    )
    assert "PRIVATE-AMBER-781" in json.dumps(network.request(1)[1]["messages"])
    assert "PRIVATE-AMBER-781" not in started.everything_saved()


@pytest.mark.covers("IN-27")
def test_a_model_that_cost_too_much_is_refused_until_its_rule_is_corrected(tmp_path, database):
    started = made_case(tmp_path, database)
    model = ScriptedModel(asks(COMPARE, cost=400_001))
    model.settings = {"prices_checked": "2026-12-29"}
    investigate(started.started, database, print, started.answer, model)
    assert replies(database)[0][1]["problem"] == COST_TOO_HIGH
    with pytest.raises(CannotUseModel, match="case 1"):
        check_cost_rule(model, database)
    other = SimpleNamespace(provider=model.provider, name="PC-8", settings=model.settings)
    check_cost_rule(other, database)
    model.settings = {"prices_checked": "2027-01-05"}  # somebody looked into it
    check_cost_rule(model, database)


@pytest.mark.covers("IN-27")
def test_a_call_that_costs_exactly_the_reservation_changes_nothing(tmp_path, database):
    started = made_case(tmp_path, database)
    model = ScriptedModel(says("I stop.", cost=400_000), says("I stop.", cost=400_000))
    investigate(started.started, database, print, started.answer, model)
    check_cost_rule(model, database)


@pytest.mark.covers("IN-27")
@pytest.mark.parametrize("version", [1, 3])
def test_too_high_a_cost_is_saved_also_if_the_reply_cannot_be(tmp_path, database, version):
    started = made_case(tmp_path, database)
    started.access.hider.add(Known("451234", is_credential=True))
    usage = {"input": 451_234, "output": 1}
    model = ScriptedModel(asks(COMPARE, cost=400_001, usage=usage))
    with pytest.raises(SecretFound):
        ask(started, model, version)
    ((cost, saved),) = replies(database)
    assert cost == 400_001 and saved == {"problem": COST_TOO_HIGH}
    assert a_call_cost_too_much(database) and "451234" not in started.everything_saved()


@pytest.mark.parametrize("version", [1, 3])
def test_no_call_starts_if_the_time_ran_out_while_it_was_reserved(
    tmp_path, database, monkeypatch, computer_sleeps, version
):
    started, network = made_case(tmp_path, database), Network()
    insert = database.insert

    def slow(table: str, **values: Any) -> int:
        row = insert(table, **values)
        if values.get("kind") == "reply":
            computer_sleeps(3_601)
        return row

    monkeypatch.setattr(database, "insert", slow)
    ask(started, Haiku(KEY, network), version)
    assert network.calls == [] and database.used(1)[1:] == (1, MOST)


@pytest.mark.covers("IN-29")
@pytest.mark.parametrize("version", [1, 3])
@pytest.mark.parametrize(
    ("header", "waits"),
    [("retry-after: 60", [60, 60]), ("x: y", [2, 4]), ("retry-after: 3500", [])],
)
def test_another_try_waits_as_long_as_the_provider_says(tmp_path, database, version, header, waits):
    """Without a number, it waits longer each time. If the time is too short, it does not wait."""
    waited: list[float] = []
    started = made_case(tmp_path, database, sleep=waited.append)
    network = Network(*[error(429, "rate_limit_error", header)] * 3)
    ask(started, Haiku(KEY, network), version)
    assert waited == waits and len(network.calls) == len(waits) + 1


def test_text_is_never_stored_for_longer_than_five_minutes(tmp_path, database):
    """An hour costs more than what is reserved. This looks at every call of a whole case."""
    answers = [message(THINKING, TEXT, USE), message(TEXT, stop="max_tokens"), message(TEXT)]
    _, network = run(tmp_path, database, *answers, message(TEXT))
    assert len(network.sent) == 4
    for number in range(4):
        _, body = network.request(number)
        assert body.pop("cache_control") == {"type": "ephemeral", "ttl": "5m"}
        assert "cache_control" not in json.dumps(body) and "ttl" not in json.dumps(body)
    assert Haiku(KEY, network).settings["stored_for_reuse"] == "5 minutes"


def test_the_closing_note_comes_from_a_call_that_allows_no_tool(tmp_path, database):
    search = USE | {"name": "run_test", "input": {"why": "Search", "action": "search"}}
    _, network = run(tmp_path, database, message(THINKING, search), message(TEXT))
    first, closing = network.request(0)[1], network.request(1)[1]
    assert (first["tool_choice"], closing["tool_choice"]) == ({"type": "auto"}, {"type": "none"})
    assert first["tools"] == closing["tools"] and first["tools"]
    assert closing["messages"][1]["content"] == [THINKING, search]


def test_nothing_is_sent_to_the_provider_without_consent(tmp_path, database):
    started, network = made_case(tmp_path, database), Network()

    def declines_the_data(question: str) -> bool:
        return "May this be sent to Anthropic" not in question

    started.approvals._ask = declines_the_data
    investigate(started.started, database, print, declines_the_data, Haiku(KEY, network))
    assert network.calls == [] and database.select("cases")[0]["mode"] == "no-ai"


def test_the_last_check_reads_everything_that_would_be_sent(tmp_path, database):
    """Also the instructions, where nothing can be hidden."""
    started, network = made_case(tmp_path, database), Network()
    started.access.hider.add(Known("engineer", is_credential=True))
    with pytest.raises(SecretFound):
        ask(started, Haiku(KEY, network), 1)
    assert network.calls == []


@pytest.mark.parametrize("word", ["global", "engineer", "adaptive", "suggest_cause", "Anthropic"])
def test_a_value_that_every_call_has_in_it_is_refused_before_anything_is_sent(
    tmp_path, database, word
):
    """Such as the region `global`. Nobody could use the AI agent with it."""
    started, network = made_case(tmp_path, database), Network()
    started.access.hider.add(Known(word))
    with pytest.raises(UnsafeValue, match="--no-ai"):
        ask(started, Haiku(KEY, network), 3)
    assert network.calls == [] and database.used(1) == (0, 0, 0)


def test_a_secret_in_the_reasoning_is_not_sent_back(tmp_path, database):
    secret = b64encode(TOKENS["CUSTOMER_B_TOKEN"].encode()).decode()
    network = Network(message({"type": "redacted_thinking", "data": secret}, USE))
    with pytest.raises(SecretFound):
        ask(made_case(tmp_path, database), Haiku(KEY, network), 3)
    assert len(network.calls) == 1


def test_no_secret_of_the_case_is_in_a_call(tmp_path, database):
    write = USE | {"input": {"why": f"I use {TOKENS['CUSTOMER_B_TOKEN']}"}}
    started, network = run(tmp_path, database, message(THINKING, write), *[message(TEXT)] * 2)
    sent = b"".join(network.sent).decode()
    assert len(network.sent) == 3 and "[CUSTOMER_B_TOKEN]" in sent
    for secret in [*TOKENS.values(), "1001", "1002"]:
        assert secret not in sent, secret


@pytest.mark.covers("IN-29")
@pytest.mark.parametrize("address", ["10.0.0.6", "127.0.0.1", "169.254.169.254", "::1"])
def test_the_provider_is_reached_only_at_a_public_address(database, address):
    asked = []

    def lookup(host: str, port: int) -> list[str]:
        asked.append((host, port))
        return [address]

    model = ai_model({"ANTHROPIC_API_KEY": KEY}, database, lookup)
    with pytest.raises(ProviderFailed):
        model.reply(ASKED, 5)
    assert asked == [("api.anthropic.com", 443)]


@pytest.mark.parametrize(
    ("host", "port"),
    [
        ("api.anthropic.com", 80),
        ("api.anthropic.com.evil.test", 443),
        ("evil.test", 443),
        ("127.0.0.1", 443),
    ],
)
def test_the_connection_of_the_provider_leads_nowhere_else(database, monkeypatch, host, port):
    """Even if `provider.py` had a mistake, or the computer had a proxy."""
    asked = []
    model = ai_model({"ANTHROPIC_API_KEY": KEY}, database, lambda *given: asked.append(given))
    with pytest.raises(Refused, match="not the address of the AI provider"):
        model._network(elapsed() + 5).connect_tcp(host, port)
    monkeypatch.setattr(provider, "ADDRESS", f"https://{host}:{port}/v1/messages")
    with pytest.raises(ProviderFailed):
        model.reply(ASKED, 5)
    assert asked == []


def test_the_key_is_not_sent_to_a_server_without_a_trusted_certificate(tmp_path):
    """The right name leads to a stranger's server on this computer."""
    with SmallServer(certificate=make_certificate(tmp_path, "api.anthropic.com")) as server:

        class Diverted(httpcore2.SyncBackend):
            def connect_tcp(self, host, port, *_: Any, **__: Any) -> httpcore2.NetworkStream:
                return super().connect_tcp("127.0.0.1", server.port)

        with pytest.raises(TemporaryError):
            Haiku(KEY, lambda deadline: Diverted()).reply(ASKED, 5)
        assert (server.connections, server.requests) == (1, [])


def test_a_proxy_of_the_computer_is_not_used(database, monkeypatch):
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    network = Network(message(TEXT))
    Haiku(KEY, network).reply(ASKED, 180)
    assert network.calls == [("api.anthropic.com", 443)]


@pytest.mark.parametrize("wants_no_ai", [True, False])
def test_without_a_usable_model_the_search_without_ai_is_offered(
    database, monkeypatch, wants_no_ai
):
    questions = []
    monkeypatch.setattr(cli.screen, "ask", lambda text: questions.append(text) or wants_no_ai)
    if wants_no_ai:
        assert cli.model_or_none(database) is None
    else:
        with pytest.raises(CannotStart, match="Add --no-ai"):
            cli.model_or_none(database)
    (question,) = questions
    assert "ANTHROPIC_API_KEY is not set" in question and "without AI" in question


@pytest.mark.parametrize("mode", ["ai", "no-ai"])
def test_the_key_of_the_provider_never_goes_to_another_api(tmp_path, database, mode):
    """Also without AI, because the key is then still in the environment."""
    given = {"mode": mode, "ai_key": KEY}
    started = StartedCase(tmp_path / "case", database, NOWHERE, **given)
    assert KEY not in started.access.hider.hide(f"The key is {KEY}.").text

    # As a file with settings can leave it. The key itself is still the same.
    same = TOKENS | {"CUSTOMER_A_TOKEN": KEY}
    for written in (f"{KEY}\r", f"{KEY}\n", f" {KEY} ", f'"{KEY}"'):
        with pytest.raises(CaseError, match="the same as ANTHROPIC_API_KEY"):
            StartedCase(
                tmp_path / "written", database, NOWHERE,
                environment=same, mode=mode, ai_key=written,
            )  # fmt: skip

    def as_user_name(text: str) -> str:
        basic = f'name = "CUSTOMER_A_TOKEN", format = "Basic", user_name = "{KEY}"'
        return text.replace('name = "CUSTOMER_A_TOKEN"', basic)

    with pytest.raises(CaseError, match="the same as ANTHROPIC_API_KEY"):
        StartedCase(tmp_path / "user", database, NOWHERE, change=as_user_name, **given)

    # Too short to be a real key, or to be hidden everywhere.
    StartedCase(tmp_path / "short", database, NOWHERE, mode=mode, ai_key="test")

    def named(text: str) -> str:
        return text.replace("CUSTOMER_A_TOKEN", "ANTHROPIC_API_KEY")

    with pytest.raises(CaseError, match="ANTHROPIC_API_KEY is the key of the AI provider"):
        StartedCase(tmp_path / "name", database, NOWHERE, change=named, mode=mode)
    for same in (KEY, f"x{KEY}", b64encode(KEY.encode()).decode()):
        same = TOKENS | {"CUSTOMER_A_TOKEN": same}
        with pytest.raises(CaseError, match="the same as ANTHROPIC_API_KEY"):
            StartedCase(tmp_path / "value", database, NOWHERE, environment=same, **given)
    with pytest.raises(CaseError, match="the same as ANTHROPIC_API_KEY"):
        StartedCase(
            tmp_path / "typed", database, NOWHERE, environment={}, ask_secret=lambda _: KEY, **given
        )


ODD_KEY = "made-up-key/orchid+732"  # it is written differently in JSON and in an address
SPELLINGS = [
    ODD_KEY,
    "made-up-key\\/orchid+732",
    "made-up-key%2Forchid%2B732",
    "made-up-key%2forchid%2b732",
    "bWFkZS11cC1rZXkvb3JjaGlkKzczMg",
]


@pytest.mark.parametrize("no_ai", [False, True], ids=["ai", "no-ai"])
def test_the_key_of_the_provider_is_nowhere_after_a_whole_case(
    tmp_path, monkeypatch, capfd, caplog, empty_home_folder, no_ai
):
    """The real commands. The key is in the environment, a log, a document, and every reply."""
    caplog.set_level(0)
    for name, value in (TOKENS | {provider.KEY_NAME: ODD_KEY}).items():
        monkeypatch.setenv(name, value)
    everywhere = " ".join(SPELLINGS)
    asked = []
    monkeypatch.setattr(cli.screen, "ask", lambda text: asked.append(text) or True)
    network = Network(
        error(529, "overloaded", "retry-after: 0", note=everywhere),
        message(TEXT | {"text": everywhere}, USE | {"input": COMPARE[1]}),
        use("search_evidence", why="Look", where="logs", query="needle"),
        use("suggest_cause", why=everywhere, units=["D1"], quotes=[], suggested_fix=everywhere),
        use("run_test", why=everywhere, action="test_cause", cause="C1"),
        message(TEXT | {"text": f"The cause is C1. {everywhere}"}),
    )
    # Only the connection to the provider is a stand-in. The tested API is a real small server.
    monkeypatch.setattr(investigation, "ApprovedNetwork", lambda *given: network(given[-1]))

    folder = tmp_path / "case"
    for name in ("logs/a.log", "docs/a.md"):
        (folder / name).parent.mkdir(parents=True)
        (folder / name).write_text(f"needle {everywhere}\n")
    made = settings_case("a", times={"a": (0, 1, "longest_effect_seconds = 0\n")})
    with SettingsApi("a") as api:
        passed, failed = (
            answer(status, {"seen": everywhere} | body, f"X-Seen: {everywhere}\r\n")
            for status, body in ((200, {"orders": []}), (403, {"code": "permission_missing"}))
        )
        api.tested = lambda values: passed if all(values.values()) else failed
        text = made["change"](CASE.replace("http://127.0.0.1:8000", api.address))
        write_case(folder, text, made["working"], made["failing"])
        files_before = contents(folder)
        cli.check(folder)
        assert api.requests == []
        cli.run(folder, no_ai=no_ai)
        cli.report(1)
        to_the_api = b"\n".join(api.requests).decode()

    with open_database() as database:
        (report,) = database.select("reports")
        saved = "\n".join(database._connection.iterdump())
    printed = capfd.readouterr()
    assert "**Verified**" in report["markdown"].text and len(api.requests) > 10
    assert len(network.calls) == (0 if no_ai else 6)
    bodies = []
    for sent in network.sent:
        head, _, body = sent.decode().partition("\r\n\r\n")
        assert head.count(ODD_KEY) == 1 and f"x-api-key: {ODD_KEY}\r\n" in f"{head}\r\n".lower()
        bodies.append(body)
    everything = {
        "the tested API": to_the_api,
        "what the provider got as data": "\n".join(bodies),
        "the report": report["markdown"].text,
        "the database": saved,
        "the files of whodiffit": "\n".join(contents(empty_home_folder).values()),
        "the questions": "\n".join(asked),
        "the screen": printed.out + printed.err,
        "the log of the program": caplog.text,
    }
    for where, text in everything.items():
        for spelling in SPELLINGS:
            assert spelling not in text, (where, spelling)
    assert contents(folder) == files_before
    assert "[HIDDEN_" in saved and "[HIDDEN_" in printed.out  # it was there to be hidden

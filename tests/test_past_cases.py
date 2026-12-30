"""Finished cases of before (docs/SECURITY.md section 6, docs/INVESTIGATOR.md section 4.3)."""

import json
from typing import Any

import pytest
from scripted_model import COMPARE, ScriptedModel, asks, says, suggest
from scripted_model import test_of as prove
from started_case import StartedCase
from table_api import TableApi, with_headers

from whodiffit.agent.tools import MOST_CHARACTERS, Tools
from whodiffit.db import open_database
from whodiffit.investigation import investigate
from whodiffit.past_cases import PastCases, matching_cases
from whodiffit.redact import Hidden, Known, SecretFound

NOWHERE = "http://127.0.0.1:9"
DAY_0 = 1_780_000_000  # 28 May 2026
LOOK = "find_past_cases", {"why": "Look at old cases"}


@pytest.fixture
def database():
    with open_database() as opened:
        yield opened


@pytest.fixture
def start(tmp_path, database):
    """The same made-up case each time. Only `version` decides."""

    def start_case(*pairs: tuple[str, str], reply: Any = None, **options: Any) -> StartedCase:
        made = with_headers("version", "zone")
        if reply:
            made["failing"]["response"] = {"status": reply[0], "body": reply[1]}

        def change(text: str) -> str:
            text = made["change"](text)
            for old, new in pairs:
                assert old in text
                text = text.replace(old, new)
            return text

        folder = tmp_path / str(len(database.select("cases")))
        given = made | {"change": change} | options
        started = StartedCase(folder, database, NOWHERE, sleep=lambda _: None, **given)
        TableApi(started, lambda bad: "target failure" if "version" in bad else "pass")
        return started

    return start_case


def solved(started: StartedCase) -> int:
    investigate(started.started, started.database, lambda _: None)
    started.database.update("cases", started.case_id, finished_at=DAY_0)
    return started.case_id


def with_ai(started: StartedCase, *replies: Any, no: tuple[str, ...] = ()) -> tuple[Any, list[str]]:
    """Yes to every question, except to those that have one of these texts."""
    seen, model = [], ScriptedModel(*replies)

    def ask(question: str) -> bool:
        seen.append(question)
        return not any(text in question for text in no)

    started.approvals._ask = started.changes._ask = ask
    investigate(started.started, started.database, seen.append, ask, model)
    return model, seen


def old_case(database, like: int, name: str, day: int, **other: Any) -> int:
    """A copy of a finished case with other values."""
    (row,) = database.select("cases", id=like)
    values = {key: value for key, value in row.items() if key != "id"}
    values |= {"name": Hidden(name), "finished_at": DAY_0 + day * 86_400} | other
    return database.insert("cases", **values)


def old_cause(database, case: int, *paths: str, label: str = "Verified") -> None:
    chosen = database.insert("change_sets", case_id=case)
    for path in paths:
        types = {f"change_type_in_{role}": "automatic" for role in ("working", "failing")}
        difference = database.insert(
            "differences", case_id=case, path=Hidden(path), changes_every_run=0, **types
        )
        database.insert("change_set_members", change_set_id=chosen, difference_id=difference)
    database.insert(
        "causes", case_id=case, change_set_id=chosen, suggested_by="search", label=label
    )


@pytest.mark.parametrize(
    ("other", "reply"),
    [
        (('api = "Practice shop"', 'api = "Another shop"'), None),
        (('endpoint = "GET ', 'endpoint = "GET  '), None),
        (("status = 403", "status = 409"), (409, {"code": "permission_missing"})),
        (('"permission_missing"', '"not_allowed"'), (403, {"code": "not_allowed"})),
        (('"/code" = "permission', '"/kind" = "permission'), (403, {"kind": "permission_missing"})),
    ],
    ids=["API", "endpoint", "status", "error code", "place of the code"],
)
def test_only_a_case_with_the_same_failure_is_found(start, database, other, reply):
    first = solved(start())
    different = start(other, reply=reply)
    found, count = matching_cases(database, different.case_id, different.access.hider)
    assert (found, count) == ([], 0)
    same = start()
    (found,), count = matching_cases(database, same.case_id, same.access.hider)
    assert (found.id, count) == (first, 1)
    (cause,) = [each for each in found.content["causes"] if each["label"] == "Verified"]
    assert cause["settings"] == ["/request/headers/x-version"]


@pytest.mark.parametrize("body", ["", 'body = { "/ok" = false }\n'], ids=["alone", "with a body"])
def test_what_must_be_in_the_reply_belongs_to_the_failure(start, database, body):
    """Two failures with the same status and different `exists` are different ones."""
    code, found = 'body = { "/code" = "permission_missing" }', []
    for place in ("permission_missing", "account_disabled", "permission_missing"):
        started = start(
            (code, f'{body}exists = ["/{place}"]'), reply=(403, {"ok": False, place: 1})
        )
        found.append(matching_cases(database, started.case_id, started.access.hider)[1])
        database.update("cases", started.case_id, state="finished", finished_at=DAY_0)
    assert found == [0, 0, 1]


def test_a_case_that_did_not_finish_is_not_found(start, database):
    first, now = solved(start()), start()
    for state in ("running", "stopped", "refused"):
        database.update("cases", first, state=state)
        assert matching_cases(database, now.case_id, now.access.hider) == ([], 0)


@pytest.mark.covers("IN-25", "SE-54")
def test_the_agent_gets_only_the_cases_that_the_user_chose(start, database):
    first = solved(start())
    for number in range(1, 7):
        case = old_case(database, first, f"Old{number}", day=number)
        old_cause(database, case, f"/settings/old-setting-{number}")
    now = start(mode="ai")
    not_these = tuple(f"past case {number}?" for number in (1, 3, 4, 5))
    model, seen = with_ai(now, asks(LOOK), says("Stop"), says("Stop"), says("Done"), no=not_these)
    shown = "\n".join(seen)
    # The five newest by name and date, but not the sixth and seventh.
    assert '1. "Old6", 2026-06-03' in shown and '5. "Old2", 2026-05-30' in shown
    assert "7 finished cases" in shown and '"Old1"' not in shown
    # What could be sent is only shown for a case that the user wants to read.
    assert '"/settings/old-setting-5"' in shown and "old-setting-6" not in shown

    (result,) = model.was_told(1)
    assert [each["name"] for each in result["cases"]] == ["Old5"] and result["more_cases"] == 6
    assert result["cases"][0] == json.loads(next(text for text in seen if text[:1] == "{"))
    sent = model.everything_sent()
    assert "old-setting-5" in sent
    for number in (1, 2, 3, 4, 6):
        assert f"Old{number}" not in sent and f"old-setting-{number}" not in sent
    saved = [json.loads(row["scope_json"].text) for row in approvals(database, now)]
    assert [each["past_case"] for each in saved if "past_case" in each] == [7, 6, 5, 4, 3]


def approvals(database, started) -> list[dict[str, Any]]:
    return database.select("approvals", case_id=started.case_id, kind="ai_data")


@pytest.mark.covers("IN-25")
@pytest.mark.parametrize(
    "no", ["Do you want to look at the newest", "May this be sent to PaperCloud: past"]
)
def test_past_cases_are_off_unless_the_user_turns_them_on(start, database, no):
    solved(start())
    now = start(mode="ai")
    model, seen = with_ai(now, asks(LOOK), says("Stop"), says("Stop"), says("Done"), no=(no,))
    assert LOOK[0] not in {tool.name for tool in model.requests[0].tools}
    assert "There is no such tool" in model.was_told(1)[0]["error"]
    assert "past case" not in model.requests[-1].messages[0].text
    assert [row["decision"] for row in approvals(database, now)][-1] == "no"
    assert any(no in question for question in seen)


def test_without_a_matching_case_nothing_is_asked(start, database):
    model, seen = with_ai(start(mode="ai"), says("Stop"), says("Stop"), says("Done"))
    assert not any("past case" in text or "same failure" in text for text in seen)


def test_a_past_case_proves_nothing(start, database):
    """The old case says that `zone` is Verified. Here it is not."""
    first = solved(start())
    old_cause(database, old_case(database, first, "Old", day=1), "/request/headers/x-zone")
    now = start(mode="ai")
    zone = suggest("D2", why="It was Verified before")
    with_ai(now, asks(LOOK), asks(COMPARE), asks(zone), asks(prove("C3")), says("Stop"), says("D"))
    (cause, *_) = database.select("causes", case_id=now.case_id)
    assert cause["label"] == "Ruled out"


def test_secrets_of_both_cases_stay_hidden(start, database):
    """A name in the old case stands for something else, and it can hold a value of this one."""
    first = solved(start())
    # The database checks what is saved for the secrets of the case that runs.
    hider, database.hider = database.hider, None
    connection = database._connection
    name = "[CUSTOMER_A_ID] and cust-1002, password=pw-77x"
    connection.execute("UPDATE cases SET name = ?", [name])
    connection.execute("UPDATE differences SET path = path || '/made-up-token-for-1001'")
    database.hider = hider
    now = start(mode="ai")
    (found,), _ = matching_cases(database, now.case_id, now.access.hider)
    text = json.dumps(found.content)
    assert "[literal:CUSTOMER_A_ID] and [CUSTOMER_B_ID]" in text
    for secret in ("cust-1002", "made-up-token", "pw-77x"):
        assert secret not in text and secret not in found.name
    assert found.id == first


def test_the_same_name_for_a_hidden_value_is_no_match(start, database):
    hidden = [('api = "Practice shop"', 'api = "Shop of cust-1001"')]
    solved(start(*hidden))
    now = start(*hidden)
    assert database.select("cases", id=now.case_id)[0]["api"].text == "Shop of [CUSTOMER_A_ID]"
    assert matching_cases(database, now.case_id, now.access.hider) == ([], 0)


def test_five_large_cases_fit_into_one_result(start, database):
    first = solved(start())
    for day in range(1, 6):
        case = old_case(database, first, 'é"\\\n' * 500, day)
        for number in range(12):
            label = "Verified" if number == 3 else "Ruled out"
            old_cause(database, case, f"/settings/{number}-{'ü' * 40}", label=label)
        old_cause(database, case, f"/settings/{'x' * 5_000}")
    now = start(mode="ai")
    found, count = matching_cases(database, now.case_id, now.access.hider)
    answer = Tools(now.started, database, past_cases=PastCases(found, count)).call(*LOOK)
    assert len(answer.text) <= MOST_CHARACTERS
    for case in json.loads(answer.text)["cases"]:
        assert case["causes"][0]["label"] == "Verified"
        assert len(case["causes"]) > 1 and len(case["causes"]) + case["more_causes"] == 13


def test_a_past_case_is_checked_once_more_before_it_is_sent(start, database):
    """A value can become a secret after the user read the case, such as a new credential."""
    solved(start())
    now = start(mode="ai")

    def later() -> Any:
        now.access.hider.add(Known("/request/headers/x-version", is_credential=True))
        return asks(LOOK)

    with pytest.raises(SecretFound):
        with_ai(now, later)


def test_a_long_name_in_another_script_leaves_room_for_the_cause(start, database):
    first = solved(start())
    database._connection.execute("UPDATE cases SET name = ?", ["漢" * 200])
    now = start()
    (found,), _ = matching_cases(database, now.case_id, now.access.hider)
    assert found.id == first and found.content["causes"][0]["label"] == "Verified"


def test_a_cause_with_very_many_settings_is_shown_in_part(start, database):
    old = old_case(database, solved(start()), "Large", day=1)
    old_cause(database, old, *(f"/settings/{n}/a-rather-long-name-of-a-setting" for n in range(60)))
    old_cause(database, old, "/request/headers/x-zone", label="Ruled out")
    now = start()
    (found, _), _ = matching_cases(database, now.case_id, now.access.hider)
    cause = found.content["causes"][0]
    assert cause["label"] == "Verified" and len(cause["settings"]) > 10
    assert len(cause["settings"]) + cause["more_settings"] == 60
    assert len(json.dumps(found.content, ensure_ascii=False)) <= 1_400


def test_the_order_of_the_fields_in_an_error_does_not_matter(start, database):
    def with_error(written: str) -> StartedCase:
        pair = '"/code" = "permission_missing"', f'"/error" = {written}'
        return start(pair, reply=(403, {"error": {"kind": "x", "code": {"a": 1, "b": 2}}}))

    old = with_error('{ kind = "x", code = { a = 1, b = 2 } }')
    database.update("cases", old.case_id, state="finished", finished_at=DAY_0)
    now = with_error('{ code = { b = 2, a = 1 }, kind = "x" }')
    assert matching_cases(database, now.case_id, now.access.hider)[1] == 1

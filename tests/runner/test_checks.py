"""Pass, target failure or unclear: docs/PRD.md section 4.1, docs/ARCHITECTURE.md section 8.1."""

import base64
import sys
from pathlib import Path

import pytest

from whodiffit.case import CaseError, ReplyCheck, Response, load_case
from whodiffit.redact import Hider, Known
from whodiffit.runner.checks import (
    HiddenReply,
    check_last_responses,
    classify,
    hide_check,
    hide_reply,
)

sys.path.append(str(Path(__file__).parents[1]))
from made_up_case import CASE, setups, write_case  # noqa: E402

PASS = {"status": 200, "body": {"/state": "ok"}}
FAILURE = {"status": 403, "body": {"/code": "permission_missing"}}
KNOWN = [
    Known("made-up-token-1", "CUSTOMER_A_TOKEN", is_credential=True),
    Known("cust-1001", "CUSTOMER_A_ID"),
    Known("cust-1002", "CUSTOMER_B_ID"),
]


@pytest.fixture
def hider():
    return Hider(KNOWN)


def result(hider, status, body, passes=PASS, fails=FAILURE):
    checks = (hide_check(ReplyCheck.model_validate(check), hider) for check in (passes, fails))
    return classify(hide_reply(Response(status=status, body=body), hider), *checks)


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, {"state": "ok", "more": 1}, "pass"),
        (403, {"code": "permission_missing"}, "target failure"),
        (403, {"code": "wrong_customer"}, "unclear"),  # the same status with another error
        (200, {"state": "OK"}, "unclear"),
        (200, {}, "unclear"),
        (429, {"code": "permission_missing"}, "unclear"),
        (200, "not an object", "unclear"),
        (200, None, "unclear"),
    ],
)
def test_the_reply_must_match_exactly_one_check(hider, status, body, expected):
    assert result(hider, status, body) == expected


def test_a_reply_that_matches_both_checks_is_unclear(hider):
    both = {"status": 200, "body": {"/a": 1}}
    assert result(hider, 200, {"a": 1}, passes=both, fails=both) == "unclear"


def test_types_count_in_a_check(hider):
    check = {"status": 200, "body": {"/n": 1}}
    for value, expected in ((1, "pass"), (True, "unclear"), ("1", "unclear"), (1.0, "unclear")):
        assert result(hider, 200, {"n": value}, passes=check) == expected


def test_a_timeout_is_unclear_unless_it_is_the_target_failure(hider):
    timed_out = HiddenReply(None, timed_out=True)
    passes, fails, timeout = (
        hide_check(ReplyCheck.model_validate(check), hider)
        for check in (PASS, FAILURE, {"timeout": True})
    )
    assert classify(timed_out, passes, fails) == "unclear"
    assert classify(timed_out, passes, timeout) == "target failure"
    assert classify(HiddenReply(None), passes, timeout) == "unclear"  # another kind of error


@pytest.mark.covers("SE-33")
def test_a_check_that_depends_on_something_left_out_is_unclear(hider):
    passes = {"status": 200, "body": {"/session/state": "ok"}}
    fails = {"status": 200, "body": {"/session/state": "locked"}}
    assert result(hider, 200, {"session": {"state": "ok"}}, passes, fails) == "pass"
    # The whole field is hidden, so nobody can say what was in it.
    for check in ({"body": {"/token/state": "ok"}}, {"exists": ["/token/state"]}):
        passes = {"status": 200, **check}
        assert result(hider, 200, {"token": {"state": "ok"}}, passes, fails) == "unclear"
    # The end of the reply was cut off.
    checks = [hide_check(ReplyCheck.model_validate(check), hider) for check in (PASS, FAILURE)]
    cut = hide_reply(Response(status=200, body={"state": "ok"}), hider)
    assert classify(HiddenReply(200, cut.content, is_incomplete=True), *checks) == "unclear"


@pytest.mark.covers("SE-33")
@pytest.mark.parametrize("damaged", [
    '{"password": "made-up"x, "state": "ok"}',
    '{"log": "{\\"token\\": \\"a\\"b\\", \\"state\\": 1}"}',
])  # fmt: skip
def test_a_check_that_needs_a_part_that_could_not_be_hidden_reliably_is_unclear(hider, damaged):
    for body, place in ((damaged, "/state"), ({"text": damaged}, "/text")):
        for check in ({"body": {place: "ok"}}, {"exists": [f"{place}/more"]}):
            passes, fails = {"status": 200, **check}, {"status": 200, "body": {place: "locked"}}
            assert result(hider, 200, body, passes, fails) == "unclear"


@pytest.mark.covers("SE-33")
def test_a_hidden_value_matches_only_when_the_check_names_it(hider):
    passes = {"status": 200, "body": {"/owner": "cust-1001"}}

    def owner(value):
        return result(hider, 200, {"owner": value}, passes)

    assert owner("cust-1001") == "pass"
    assert owner("cust-1002") == "unclear"  # two hidden values are not a match
    assert owner(base64.b64encode(b"cust-1001").decode()) == "unclear"
    assert owner("[CUSTOMER_A_ID]") == "unclear"  # real text that looks like the hidden value
    # The failure check reads the hidden value too, and does not name it.
    fails = {"status": 200, "body": {"/owner": "nobody"}}
    assert result(hider, 200, {"owner": "cust-1001"}, passes, fails) == "unclear"
    assert result(hider, 200, {"owner": "nobody"}, passes, fails) == "target failure"


def test_a_place_with_a_hidden_name_is_found(hider):
    passes = {"status": 200, "body": {"/cust-1001~1x/state": "ok"}}
    assert result(hider, 200, {"cust-1001/x": {"state": "ok"}}, passes) == "pass"


def credentials():
    return {"working": "made-up-token-1", "failing": "made-up-token-2"}


def test_the_last_known_responses_must_fit_the_checks(tmp_path):
    case = load_case(write_case(tmp_path / "case"))
    check_last_responses(case, Hider(case.known_values(credentials())))

    working, failing = setups()
    failing["response"]["body"]["code"] = "something else"
    case = load_case(write_case(tmp_path / "case", CASE, working, failing))
    with pytest.raises(CaseError, match="failing setup should be a target failure"):
        check_last_responses(case, Hider(case.known_values(credentials())))


def test_a_word_that_is_also_in_a_secret_field_can_still_be_checked(tmp_path):
    """The word gets a name everywhere, also in the checks, so the result stays the same."""
    working, failing = setups()
    failing["settings"]["access_token"] = "permission_missing"
    case = load_case(write_case(tmp_path / "case", CASE, working, failing))
    hider = Hider(case.known_values({"working": "made-up-token-1", "failing": "made-up-token-2"}))
    assert (
        "permission_missing" not in hide_reply(case.setups["failing"].response, hider).content.text
    )
    check_last_responses(case, hider)

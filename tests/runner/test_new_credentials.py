"""A change that works only with a new credential, which the user types (ARCHITECTURE.md 6)."""

import pytest
from settings_api import FAILED, PASSED, SettingsApi, settings_case
from started_case import TOKENS

from whodiffit.investigation import investigate
from whodiffit.runner.runner import CaseStopped

PROVIDER_KEY = "made-up-key-orchid-732"
IN_THE_TOKEN = "longest_effect_seconds = 0\nnew_credential = true\n"


class TokenApi(SettingsApi):
    """Its tokens keep the settings of the moment when they were made."""

    def __init__(self, names: str):
        super().__init__(names)
        first = zip(TOKENS.values(), self.values.items(), strict=True)
        self.tokens = {token: (customer, dict(values)) for token, (customer, values) in first}
        self.used: list[str] = []
        self.matters = names  # the settings that can cause the failure
        self.tested = self.by_token

    def make_token(self, question: str, seconds: float | None = None) -> str:
        """What the user does when they are asked."""
        customer = "cust-1002" if "The failing setup" in question else "cust-1001"
        token = f"made-up-new-token-{len(self.tokens)}"
        self.tokens[token] = customer, dict(self.values[customer])
        return token

    def by_token(self, values: dict) -> bytes:
        head = self.requests[-1].decode().lower()
        token = head.partition("authorization: bearer ")[2].partition("\r\n")[0]
        self.used.append(token)
        values = self.tokens[token][1]
        return PASSED if all(values[name] for name in self.matters) else FAILED


def case_with(settling: str = IN_THE_TOKEN, names: str = "a") -> dict:
    return settings_case(names, times=dict.fromkeys(names, (0, 5, settling)))


def cause_of(started) -> int:
    return started.runner.add_cause(started.runner.units[:1], "search")


@pytest.mark.parametrize(
    ("settling", "label"),
    [(IN_THE_TOKEN, "Verified"), ("longest_effect_seconds = 0\n", "Ruled out")],
)
def test_the_cause_is_found_only_with_new_credentials(start, database, settling, label):
    with TokenApi("a") as api:
        started = start(api.address, ask_secret=api.make_token, **case_with(settling))
        started.runner.check_start()
        assert started.runner.prove(cause_of(started)) == label
        assert api.values == {"cust-1001": {"a": 1}, "cust-1002": {"a": 0}}
    new = [token for token in api.tokens if token not in TOKENS.values()]
    assert len(new) == (4 if label == "Verified" else 0)  # one for each test
    assert api.used[-1] in TOKENS.values()  # the readings after a test use the first one again
    for text in (*started.shown, started.everything_saved()):
        assert "made-up-new-token" not in text


def test_the_user_is_told_before_the_change(start):
    with TokenApi("a") as api:
        started = start(api.address, ask_secret=api.make_token, **case_with())
        started.runner.check_start()
        started.runner.prove(cause_of(started))
    note = "you will be asked for a new"
    assert note not in started.shown[0]
    assert all(note in question for question in started.shown[1:])


def test_a_whole_case_is_solved_with_new_credentials(start, database):
    with TokenApi("ab") as api:
        case = case_with(names="ab")
        api.matters = "a"
        started = start(api.address, ask_secret=api.make_token, **case)
        investigate(started.started, database, lambda _: None)
        assert api.values["cust-1002"] == {"a": 0, "b": 0}
    (report,) = database.select("reports")
    assert "**Verified**" in report["markdown"].text
    assert "made-up-new-token" not in started.everything_saved()


@pytest.mark.parametrize(
    "typed",
    ["", "short", "made-up\nnew-token", *TOKENS.values(), PROVIDER_KEY, f"x{PROVIDER_KEY}"],
    ids=[
        "empty",
        "short",
        "two lines",
        "the working one",
        "the failing one",
        "the key of the AI provider",
        "that key inside it",
    ],
)
def test_an_unusable_new_credential_only_ends_the_test(start, database, typed):
    with TokenApi("a") as api:
        given = case_with() | {"ai_key": PROVIDER_KEY}
        started = start(api.address, ask_secret=lambda *_: typed, **given)
        started.runner.check_start()
        used = len(api.used)
        cause = cause_of(started)
        started.runner.prove(cause)
        assert set(api.used[used:]) <= set(TOKENS.values())
        assert api.values["cust-1002"] == {"a": 0} and api.values["cust-1001"] == {"a": 1}
    tests = [test for test in database.select("tests") if test["kind"] != "start"]
    assert tests and all((t["valid"], t["result"]) == (0, None) for t in tests)
    assert "No new credential was given" in tests[0]["invalid_reason"]
    (row,) = database.select("causes", id=cause)
    assert row["label"] not in ("Verified", "Ruled out")


def test_a_credential_is_new_for_one_test_only(start, database):
    """The one from the first test still holds the settings of that test."""
    with TokenApi("a") as api:
        first = []

        def same_again(question, seconds):
            first.append(first[0] if first else api.make_token(question))
            return first[0]

        started = start(api.address, ask_secret=same_again, **case_with())
        started.runner.check_start()
        assert started.runner.prove(cause_of(started)) != "Verified"
    results = [t["valid"] for t in database.select("tests") if t["kind"] != "start"]
    assert results[0] == 1 and set(results[1:]) == {0}


def test_only_the_tested_request_uses_the_new_credential(start):
    """The one that is always there must still be able to check and undo."""
    with SettingsApi("a") as api:
        started = start(api.address, **case_with())
        started.sender.new_credential = "made-up-new-token-1"
        started.send("failing")
        started.send("failing", "check /settings/a")
        tested, check = api.requests
    assert b"Bearer made-up-new-token-1\r\n" in tested
    assert b"Bearer made-up-token-for-1002\r\n" in check


def test_waiting_for_a_new_credential_does_not_use_the_time_for_undoing(start, database):
    now, offered = [0.0], []

    def too_slow(question, seconds):
        offered.append(seconds)
        now[0] += seconds + 1
        return "made-up-new-token-1"

    with TokenApi("a") as api:
        started = start(api.address, ask_secret=too_slow, clock=lambda: now[0], **case_with())
        started.runner.check_start()
        with pytest.raises(CaseStopped, match="time limit"):
            started.runner.prove(cause_of(started))
        assert api.values == {"cust-1001": {"a": 1}, "cust-1002": {"a": 0}}
    assert 0 < offered[0] < started.case.rules.limits.minutes * 60
    assert [change["state"] for change in database.select("changes")] == ["restored"]

"""`whodiffit check`, and what the user is asked before anything is sent."""

import os
import re

import pytest
from made_up_case import CASE, setups, write_case
from settings_api import settings_case
from small_server import SmallServer
from started_case import TOKENS, StartedCase

from whodiffit import cli
from whodiffit.case import CaseError, load_case
from whodiffit.compare import compare_setups
from whodiffit.db import open_database
from whodiffit.investigation import warnings_about
from whodiffit.report import save_report
from whodiffit.runner.guard import Declined

NOWHERE = "http://127.0.0.1:8000"


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    """Runs the command with a person who gives this answer. Returns what is on the screen."""

    def run(answer=True, tokens=TOKENS, **files) -> str:
        screen = cli.Screen()
        monkeypatch.setattr(cli, "screen", screen)
        monkeypatch.setattr(screen, "ask", lambda question: (screen.show(question), answer)[1])
        for name, value in tokens.items():
            monkeypatch.setenv(name, value)
        cli.check(write_case(tmp_path / "case", **files))
        return capsys.readouterr().out

    return run


def test_check_shows_the_differences_and_requests_and_does_nothing(check, empty_home_folder):
    with SmallServer() as server:
        case = CASE.replace(NOWHERE, server.address)
        shown = check(case=case)
        assert server.connections == 0
    assert '"/settings/region"' in shown and '"us"' in shown and '"eu"' in shown
    assert "with your help" in shown  # the permission, which only the user can give
    assert "/v1/customers/{customer}/settings/region" in shown and "{value}" in shown
    assert "Nothing was sent, and nothing was saved." in shown
    assert "Warning" not in shown
    for secret in (*TOKENS.values(), "cust-1001", "cust-1002"):
        assert secret not in shown
    assert os.listdir(empty_home_folder) == []


def test_check_shows_only_names_if_the_credentials_may_not_be_read(check, empty_home_folder):
    shown = check(answer=False, tokens={})
    assert '"/settings/region"' in shown
    after = shown[shown.index("Without the credentials") :]
    assert '"us"' not in after and "{customer}" not in after
    assert os.listdir(empty_home_folder) == []


def test_check_refuses_a_case_that_could_not_be_carried_out(check):
    pair = setups()
    pair[0]["settings"]["api_key"], pair[1]["settings"]["api_key"] = "made-up-one", "made-up-two"
    case = CASE.replace("settings/region", "settings/api_key")
    with pytest.raises(CaseError, match="could not be put back after a crash"):
        check(case=case, working=pair[0], failing=pair[1])


def test_check_refuses_to_change_a_setting_that_holds_a_short_id(check):
    """Only the name of its field shows that it is hidden, so that it could not be put back."""
    working, failing = setups()
    working["settings"]["customer"], failing["settings"]["customer"] = "other", "4217"
    case = CASE.replace("settings/region", "settings/customer").replace("cust-1002", "4217")
    with pytest.raises(CaseError, match="could not be put back after a crash"):
        check(case=case, working=working, failing=failing)


def test_check_refuses_checks_that_do_not_fit_the_last_responses(check):
    with pytest.raises(CaseError, match="last known response of the working setup"):
        check(case=CASE.replace("status = 200", "status = 201"))


def test_check_shows_which_differences_change_together(check):
    group = 'groups = [["/settings/region", "/permissions/write"]]\n\n[targets.working]'
    shown = check(case=CASE.replace("[targets.working]", group, 1))
    assert re.findall("Differences .* always change together, in this order", shown) == [
        "Differences 4 and 1 always change together, in this order"
    ]
    assert "always change together" not in check()


def test_a_secret_in_a_name_is_hidden_also_without_the_credentials(check):
    pair = setups()
    for setup, value in zip(pair, "ab", strict=True):
        setup["settings"]["eyJhbGci.eyJzdWI.c2ln"] = value
    shown = check(answer=False, working=pair[0], failing=pair[1])
    assert "eyJ" not in shown and '"/settings/' in shown


TOKEN = "made-up/tok~for+1001="


def with_secrets(customer: str) -> dict:
    """Secrets where hiding is hard: in the path of a difference, and IDs too short to hide in any
    text. Items of lists without an order stand in the path of their difference.
    """
    working, failing = setups()
    working["settings"] |= {
        "scopes": {TOKEN: True, "cust-1002": 1, "shop/acme~corp": 1},
        "members": [customer, int(customer) if customer.isdecimal() else customer, "eu"],
        "customer": customer,
        "password": "p-77x!",
    }
    failing["settings"] |= {"scopes": {}, "members": [], "customer": "", "password": "p-88x!"}
    working["permissions"] += [
        "shop/acme~corp",
        {"customer": customer},
        {"token": ["x9z!"]},
        {"note": "shop/acme~corp", "tenant": customer, "cust": "cust-1002"},
    ]
    working["request"]["headers"]["x-account"] = "q7x"
    failing["request"]["headers"]["x-account"] = "r9y"
    working["request"]["path"] = f"/v1/customers/{customer}/orders"
    for setup in (working, failing):
        setup["response"]["body"]["customer"] = customer

    def change(text: str) -> str:
        text = text.replace("cust-1001", customer)
        top = 'hidden_values = ["shop/acme~corp", "q7x", "r9y"]\n'
        top += 'customer_id_fields = ["members", "tenant", "x-account"]\n'
        text = text.replace("unordered = [", f'{top}unordered = ["/settings/members", ')
        text = text.replace('exists = ["/orders"]', f'body = {{ "/customer" = "{customer}" }}')
        text = text.replace(
            '{ "/code" = "permission_missing" }',
            f'{{ "/code" = "permission_missing", "/customer" = "{customer}" }}',
        )
        # The user makes these changes, so their paths are also in the rules and in the plan.
        manual = text[text.index('kind = "manual"') :]
        for path in (
            f'/permissions/json:{{"customer": "{customer}"}}',
            f"/settings/members/{customer}",
            "/settings/customer",
        ):
            text += "\n[[changes]]\n" + manual.replace('"/permissions/write"', f"'{path}'") + "\n"
        return text + '\n[[changes]]\nkind = "request"\npath = "/request/headers/x-account"\n'

    return {"change": change, "working": working, "failing": failing}


SECRETS = [TOKEN, "made-up~1tok~0for+1001=", "shop/acme~corp", "shop~1acme~0corp", "x9z!"]
SECRETS += ["p-77x!", "p-88x!", "cust-1002", "q7x", "r9y"]
LONG_TOKENS = TOKENS | {"CUSTOMER_A_TOKEN": TOKEN}


def visible(text: str, customer: str) -> list[str]:
    """The secrets in a text. A short ID can be part of a random number, which is no secret."""
    found = [secret for secret in SECRETS if secret in text]
    return found + re.findall(rf"(?<![\w.]){customer}(?!\w)", text)


@pytest.mark.covers("SE-38")
@pytest.mark.parametrize("customer", ["4217", "zq1w"])
@pytest.mark.parametrize("answer", [True, False])
def test_check_shows_no_secret(check, answer, customer):
    files = with_secrets(customer)
    case = files.pop("change")(CASE)
    shown = check(answer=answer, tokens=LONG_TOKENS, case=case, **files)
    names = shown if answer else shown[shown.index("Without the credentials") :]
    # The credential is not known yet if the user says no. It is the name of a field here, and only
    # names are shown then.
    assert [each for each in visible(names, customer) if answer or each not in SECRETS[:2]] == []
    assert '"/settings/region"' in names


def test_without_the_credentials_only_the_list_is_named_and_not_its_items(check):
    files = with_secrets("4217")
    shown = check(answer=False, tokens={}, case=files.pop("change")(CASE), **files)
    names = shown[shown.index("Without the credentials") :]
    assert names.count('"/permissions"') == 1 and "/permissions/" not in names
    assert names.count("(items of this list)") == 2


@pytest.mark.covers("SE-38")
@pytest.mark.parametrize("customer", ["4217", "zq1w"])
def test_no_secret_is_saved_or_reported(tmp_path, customer):
    options = with_secrets(customer) | {"environment": LONG_TOKENS}
    with open_database() as database:
        started = StartedCase(tmp_path / "case", database, NOWHERE, **options)
        save_report(database, 1)
        (report,) = database.select("reports")
        assert visible("\n".join(started.shown), customer) == []
        assert visible(report["markdown"].text, customer) == []
        assert visible(started.everything_saved(), customer) == []
        assert "/settings/region" in report["markdown"].text


@pytest.mark.parametrize("number", [1, 2])
def test_ctrl_c_at_a_question_keeps_nothing_about_the_case(tmp_path, number):
    class Interrupted(StartedCase):
        def answer(self, question):
            if len(self.shown) == number:
                raise KeyboardInterrupt
            return super().answer(question)

    with open_database() as database:
        with pytest.raises(KeyboardInterrupt):
            Interrupted(tmp_path / "case", database, NOWHERE)
        saved = database.select("approvals")
        assert len(saved) == number and [row["scope_json"] for row in saved] == [None] * number


def warnings(folder, text=None, **files) -> list[str]:
    case = load_case(write_case(folder, text or CASE, **files))
    return warnings_about(case, compare_setups(case))


@pytest.mark.parametrize(("settings", "is_low"), [(8, False), (9, True)])
def test_a_low_request_limit_gives_a_warning(tmp_path, settings, is_low):
    """The default is 600, and 250 + 40 for each setting is advised."""
    names = "abcdefghi"[:settings]
    files = settings_case(names, times=dict.fromkeys(names, (0, 5, "longest_effect_seconds = 0\n")))
    text = files.pop("change")(CASE)
    found = warnings(tmp_path / "case", text, **files)
    assert ["at least 610" in each for each in found] == [True] * is_low


@pytest.mark.parametrize(("requests", "is_low"), [(290, False), (289, True)])
def test_the_advised_limit_itself_gives_no_warning(tmp_path, requests, is_low):
    """This case has one setting that is changed on the server."""
    limit = f"[limits]\nrequests = {requests}\n\n[targets.working]"
    found = warnings(tmp_path / "case", CASE.replace("[targets.working]", limit, 1))
    assert ["at least 290" in each for each in found] == [True] * is_low


@pytest.mark.parametrize(("customer", "is_short"), [("shop-2", False), ("shop2", True)])
def test_a_short_customer_id_gives_a_warning(tmp_path, customer, is_short):
    text = CASE.replace("cust-1002", customer)
    found = warnings(tmp_path / "case", text)
    assert ["fewer than 6 characters" in each for each in found] == [True] * is_short


def test_a_short_resource_id_gives_a_warning(tmp_path):
    credential = 'credential = { name = "CUSTOMER_A_TOKEN" }'
    text = CASE.replace(credential, f'{credential}\nresources = {{ order = "77" }}')
    (found,) = warnings(tmp_path / "case", text)
    assert "a resource ID" in found and "77" not in found


def other_operation() -> dict:
    _, failing = setups()
    failing["request"]["path"] = "/v1/customers/{customer}/invoices"
    return failing


def test_two_different_operations_give_a_warning(tmp_path):
    (found,) = warnings(tmp_path / "case", failing=other_operation())
    assert "do not look like the same operation" in found


def test_the_user_confirms_that_two_requests_are_the_same_operation(tmp_path):
    with open_database() as database:
        started = StartedCase(tmp_path / "case", database, NOWHERE, failing=other_operation())
    access, question, *targets = started.shown
    assert "GET" in question and "/invoices" in question and "/orders" in question
    assert "Should they do the same thing?" in question
    assert "cust-100" not in question and len(targets) == 2


def test_nothing_is_sent_or_kept_if_they_are_not_the_same_operation(tmp_path):
    with open_database() as database, SmallServer() as server:
        with pytest.raises(Declined):
            StartedCase(
                tmp_path / "case",
                database,
                server.address,
                failing=other_operation(),
                answers=(True, False),
            )
        assert server.connections == 0
        (case,) = database.select("cases")
        assert (case["state"], case["name"]) == ("refused", None)
        assert [row["scope_json"] for row in database.select("approvals")] == [None]
        assert not database.select("setups")


def test_a_missing_credential_is_asked_for_only_after_the_approval(tmp_path):
    asked = []

    def ask_secret(question, seconds=None):
        asked.append(question)
        return TOKENS["CUSTOMER_B_TOKEN"]

    options = {
        "environment": {"CUSTOMER_A_TOKEN": TOKENS["CUSTOMER_A_TOKEN"]},
        "ask_secret": ask_secret,
    }
    with open_database() as database:
        with pytest.raises(Declined):
            StartedCase(tmp_path / "case", database, NOWHERE, answers=(False,), **options)
        assert asked == []
        started = StartedCase(tmp_path / "case", database, NOWHERE, **options)
        (question,) = asked
        assert "CUSTOMER_B_TOKEN" in question and "failing setup" in question
        assert started.access.credentials["failing"] == TOKENS["CUSTOMER_B_TOKEN"]
        assert TOKENS["CUSTOMER_B_TOKEN"] not in started.everything_saved()


@pytest.mark.parametrize(
    ("typed", "words"), [("", "is not set"), ("made-up\x1btoken", "cannot be sent")]
)
def test_a_typed_credential_that_cannot_be_used_stops_the_start(tmp_path, typed, words):
    with open_database() as database, pytest.raises(CaseError, match=words):
        StartedCase(
            tmp_path / "case",
            database,
            NOWHERE,
            environment={},
            ask_secret=lambda question, seconds=None: typed,
        )


@pytest.mark.parametrize("content", [b"\xff\xfe not text", None])
def test_a_log_that_cannot_be_used_is_refused_before_anything_is_sent(check, tmp_path, content):
    log = tmp_path / "case" / "logs" / "app.log"
    log.parent.mkdir(parents=True)
    if content is None:
        log.symlink_to("/nowhere")
    else:
        log.write_bytes(content)
    problem = "is a link" if content is None else "not UTF-8"
    with pytest.raises(CaseError, match=problem):
        check()
    with SmallServer() as server, open_database() as database:
        with pytest.raises(CaseError, match=problem):
            StartedCase(tmp_path / "case", database, server.address)
        assert server.connections == 0 and database.select("cases") == []


def test_a_bad_log_does_not_stop_a_restore(tmp_path):
    folder = write_case(tmp_path / "case")
    (folder / "logs").mkdir()
    (folder / "logs" / "app.log").write_bytes(b"\xff")
    assert load_case(folder).rules.api

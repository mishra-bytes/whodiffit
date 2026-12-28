"""Loading a case folder: F2, and the file rules in docs/SECURITY.md section 7."""

import json
import os
import time
from pathlib import Path

import pytest
from made_up_case import CASE, setups, write_case
from practice_shop import creating

from whodiffit.case import (
    EVIDENCE_FILE_LIMIT,
    SETUP_FILE_LIMIT,
    CaseError,
    evidence_files,
    load_case,
    read_case_file,
    read_evidence,
)
from whodiffit.redact import Hider

CREDENTIALS = {"working": "made-up-token-1", "failing": "made-up-token-2"}


@pytest.fixture
def folder(tmp_path):
    return write_case(tmp_path / "case")


def refused(folder) -> str:
    with pytest.raises(CaseError) as error:
        load_case(folder)
    return str(error.value)


def test_f2_both_setups_and_all_rules_are_loaded(folder):
    case = load_case(folder)
    assert case.setups["working"].settings == {"region": "eu", "currency": "EUR"}
    assert case.setups["failing"].permissions == ["read"]
    assert case.setups["failing"].response.status == 403
    assert case.setups["working"].request.headers["x-api-version"] == "2026-06"
    assert case.rules.pass_check.exists == ["/orders"]
    assert case.rules.failure_check.body == {"/code": "permission_missing"}
    assert case.rules.targets["failing"].customer == "cust-1002"
    assert [change.kind for change in case.rules.changes] == ["request", "server", "manual"]
    assert case.rules.limits.values().requests == 600
    assert case.is_same_operation()


@pytest.mark.parametrize("name", ["case.toml", "working.json", "failing.json"])
def test_a_missing_file_gives_a_clear_error(folder, name):
    (folder / name).unlink()
    assert refused(folder) == f"{name} is missing."


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('tested_request_changes = "nothing"\n', "", "tested_request_changes: Field required"),
        ('changes = "nothing"', 'changes = "something"', "tested_request_changes"),
        ("ignores_capitals = false\n", "", "`ignores_capitals` must say"),
        ('exists = ["/orders"]\n', "", "a status alone is not enough"),
        ("[targets.failing]", "[targets.other]", "targets"),
        ('kind = "manual"', 'kind = "made-up-secret"', "`kind` must be"),
        ('undo = { method = "PUT"', 'undid = { method = "PUT"', "undo: Field required"),
        ("wait_seconds = 0", 'wait_seconds = "0"', "wait_seconds"),
        ('network = ["127.0.0.1"]', 'network = "public"', "Use https://"),
        ('network = ["127.0.0.1"]', 'network = ["127.0.0.1", "10.0.0.5"]', "Use https://"),
        ('"http://127.0.0.1:8000"', '"https://аpi.example.com"', "address"),  # a Cyrillic letter
        ('"http://127.0.0.1:8000"', '"https://user@api.example.com"', "address"),
        ('network = ["127.0.0.1"]', 'network = ["127.0.0.0/8"]', "exact addresses"),
        ('name = "CUSTOMER_A_TOKEN"', 'name = "A TOKEN"', "credential.name"),
        ('path = "/request/headers/x-api', 'path = "/settings/x-api', "only a path in /request/"),
        ('setup = "failing"\ncheck', 'setup = "both"\ncheck', "setup"),
        ('api = "Practice shop"', 'api = "x"\nauto_approve = true', "?: Extra inputs"),
        ('api = "Practice shop"', "api = made-up-secret", "Look at line 3"),
    ],
)
def test_missing_or_wrong_information_gives_a_clear_error(tmp_path, old, new, message):
    assert old in CASE
    text = refused(write_case(tmp_path / "case", CASE.replace(old, new)))
    assert message in text
    assert "made-up-secret" not in text


def test_an_error_never_shows_what_was_in_the_file(tmp_path):
    working, _ = setups()
    working["made-up-secret"] = 1
    working["request"]["headers"]["made-up-secret"] = {"a": "made-up-secret"}
    text = refused(write_case(tmp_path / "case", working=working))
    assert "made-up-secret" not in text
    assert "request.headers" in text


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b'{"a": 1, "a": 2}', "appears twice"),
        (b'{"a": {"\\ud800": 2}}', "only half of a character"),
        (b'{"a": ["x\\udc00"]}', "only half of a character"),
        (b'{"a": NaN}', "not JSON"),
        (b"{\n\n!", "line 3"),
        (b'{"a": "\xff"}', "not UTF-8"),
        (b"[" * 200_000, "too many levels"),
        (b" " * (SETUP_FILE_LIMIT + 1), "larger than 1 MB"),
    ],
)
def test_wrong_json_gives_a_clear_error(folder, content, message):
    (folder / "working.json").write_bytes(content)
    assert message in refused(folder)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("headers", {"X-A": "1", "x-a": "2"}),
        ("path", "/v1/orders?page=1"),
        ("headers", {"authorization": "Bearer made-up-secret"}),
        ("method", "TRACE"),
    ],
)
def test_an_unclear_request_is_refused(tmp_path, field, value):
    working, failing = setups()
    working["request"][field] = value
    assert "made-up-secret" not in refused(write_case(tmp_path / "case", working=working))


def test_requests_that_do_not_look_alike_are_noticed(tmp_path):
    for field, value in (("method", "POST"), ("path", "/v1/customers/{customer}/invoices")):
        working, _ = setups()
        working["request"][field] = value
        assert not load_case(write_case(tmp_path / "case", working=working)).is_same_operation()


def test_a_missing_body_is_not_a_null_body(tmp_path):
    working, failing = setups()
    working["request"]["body"] = None
    case = load_case(write_case(tmp_path / "case", working=working, failing=failing))
    assert case.setups["working"].request.has_body
    assert not case.setups["failing"].request.has_body


def test_customer_ids_and_credentials_become_known_values(tmp_path):
    text = 'hidden_values = ["listed-value"]\n' + CASE.lstrip()
    case = load_case(write_case(tmp_path / "case", text))
    hider = Hider(case.known_values(CREDENTIALS))
    raw = "made-up-token-1 made-up-token-2 cust-1001 cust-1002 listed-value"
    assert hider.hide(raw).text == (
        "[CUSTOMER_A_TOKEN] [CUSTOMER_B_TOKEN] [CUSTOMER_A_ID] [CUSTOMER_B_ID] [HIDDEN_1]"
    )


def test_a_listed_resource_is_hidden_and_a_short_one_only_in_its_own_field(tmp_path):
    credential = 'credential = { name = "CUSTOMER_A_TOKEN" }'
    resources = 'resources = { order = "order-7788", shelf = "77" }'
    text = 'customer_id_fields = ["X-Shop"]\n' + CASE.lstrip()
    text = text.replace(credential, f"{credential}\n{resources}")
    hider = Hider(load_case(write_case(tmp_path / "case", text)).known_values(CREDENTIALS))
    assert hider.hide("GET /orders/order-7788 77").text == "GET /orders/[HIDDEN_1] 77"
    hidden = json.loads(hider.hide_json({"shelf": "77", "x-shop": "77", "count": "77"}).text)
    assert hidden == {"shelf": "[HIDDEN_2]", "x-shop": "[HIDDEN_2]", "count": "77"}


def test_a_short_id_is_hidden_in_every_header_named_after_it(tmp_path):
    """Capitals do not matter in the name of a header."""
    credential = 'credential = { name = "CUSTOMER_A_TOKEN" }'
    text = CASE.replace(credential, f'{credential}\nresources = {{ X-Shelf = "77" }}')
    _, failing = setups()
    failing["response"]["headers"] = {"X-Shelf": "77"}
    case = load_case(write_case(tmp_path / "case", text, failing=failing))
    headers = case.setups["failing"].response.headers
    assert headers == {"x-shelf": "77"}
    hidden = Hider(case.known_values(CREDENTIALS)).hide_json({"headers": headers})
    assert "77" not in hidden.text
    failing["response"]["headers"]["x-shelf"] = "78"
    with pytest.raises(CaseError, match="a header name appears twice"):
        load_case(write_case(tmp_path / "case", text, failing=failing))


# --- Files


def make_link(folder, outside):
    (folder / "logs" / "app.log").symlink_to(outside / "secret.log")


def make_hard_link(folder, outside):
    os.link(outside / "secret.log", folder / "logs" / "app.log")


def make_pipe(folder, outside):
    os.mkfifo(folder / "logs" / "app.log")


def make_folder(folder, outside):
    (folder / "logs" / "app.log").mkdir()


def make_linked_folder(folder, outside):
    (folder / "logs" / "inner").symlink_to(outside)


def make_linked_logs(folder, outside):
    (folder / "logs").rmdir()
    (folder / "logs").symlink_to(outside)


@pytest.mark.covers("SE-53")
@pytest.mark.parametrize(
    ("make", "name"),
    [
        (make_link, "logs/app.log"),
        (make_hard_link, "logs/app.log"),
        (make_pipe, "logs/app.log"),
        (make_folder, "logs/app.log"),
        (make_linked_folder, "logs/inner/secret.log"),
        (make_linked_logs, "logs/secret.log"),
    ],
)
def test_a_file_that_is_not_an_ordinary_one_is_refused_at_once(tmp_path, folder, make, name):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.log").write_text("not part of the case")
    (folder / "logs").mkdir()
    make(folder, outside)
    started = time.monotonic()
    with pytest.raises(CaseError):
        read_case_file(folder, name, 1000)
    if make is not make_folder:  # a folder with a file's name holds nothing to read
        with pytest.raises(CaseError):
            list(read_evidence(folder))
    assert time.monotonic() - started < 1


@pytest.mark.covers("SE-53")
def test_a_device_is_refused(tmp_path):
    with pytest.raises(CaseError):
        read_case_file(Path("/dev"), "null", 1000)


@pytest.mark.parametrize(
    "name", ["../outside.log", "logs/../case.toml", "/etc/hosts", "logs//a", ""]
)
def test_a_path_out_of_the_case_folder_is_refused(tmp_path, folder, name):
    (tmp_path / "outside.log").write_text("x")
    with pytest.raises(CaseError):
        read_case_file(folder, name, 1000)


def test_logs_and_documents_are_read_in_a_fixed_order(folder):
    for name in ("logs/b.log", "logs/a.txt", "docs/api.md", "logs/.DS_Store"):
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(name)
    assert list(read_evidence(folder)) == [
        ("logs/a.txt", "logs/a.txt"),
        ("logs/b.log", "logs/b.log"),
        ("docs/api.md", "docs/api.md"),
    ]


def test_a_case_without_logs_or_documents_is_fine(folder):
    assert list(read_evidence(folder)) == []


@pytest.mark.parametrize("name", ["logs/app.zip", "logs/app", "logs/\x1b[31m.exe"])
def test_other_kinds_of_file_are_refused_with_a_clear_message(folder, name):
    (folder / "logs").mkdir()
    (folder / name).write_text("x")
    with pytest.raises(CaseError, match="must be one of .log, .txt, .md, .json") as error:
        evidence_files(folder, "logs")
    assert "\x1b" not in str(error.value)


def test_logs_have_a_size_limit(folder, monkeypatch):
    (folder / "logs").mkdir()
    (folder / "logs" / "a.log").write_bytes(b"x" * (EVIDENCE_FILE_LIMIT + 1))
    with pytest.raises(CaseError, match="larger than 20 MB"):
        list(read_evidence(folder))
    monkeypatch.setattr("whodiffit.case.ALL_EVIDENCE_LIMIT", 15)
    for name in ("a.log", "b.log"):
        (folder / "logs" / name).write_bytes(b"x" * 10)
    with pytest.raises(CaseError, match="together"):
        list(read_evidence(folder))


# --- A change that could never be settled


def without_audit_log(text):
    return text.replace('audit_log = "Admin page, Audit log"\n', "")


def test_a_server_change_that_nothing_can_settle_is_refused(tmp_path):
    text = without_audit_log(CASE)
    line = 'path = "/settings/region"\n'
    for more in ("", "finished_when_seen = true\n"):  # that one never settles what did nothing
        with pytest.raises(CaseError, match="lost reply would block this target for good"):
            load_case(write_case(tmp_path / "case", text.replace(line, line + more)))
    for more in ("longest_effect_seconds = 30\n", 'audit_log = "Admin page"\n'):  # one is enough
        load_case(write_case(tmp_path / "case", text.replace(line, line + more)))


def test_a_created_item_that_nothing_can_settle_is_refused(tmp_path):
    options = creating(settling="")
    text = options["change"](CASE)
    pair = options["working"], options["failing"]
    load_case(write_case(tmp_path / "case", text, *pair))
    before, item, after = text.partition("[created_item]")
    with pytest.raises(CaseError, match="created_item: a lost reply"):
        load_case(write_case(tmp_path / "case", before + item + without_audit_log(after), *pair))


@pytest.mark.parametrize("name", ["repeat_rules", "repeats", "rounds"])
def test_a_case_cannot_change_the_repeat_rules(tmp_path, name):
    with pytest.raises(CaseError, match="Extra inputs are not permitted"):
        load_case(write_case(tmp_path / "case", f"{name} = 1\n{CASE}"))


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read every folder")
def test_a_folder_of_logs_that_cannot_be_read_is_not_skipped(folder):
    closed = folder / "logs" / "closed"
    closed.mkdir(parents=True)
    closed.chmod(0)
    try:
        with pytest.raises(CaseError, match="logs/closed cannot be read"):
            evidence_files(folder, "logs")
    finally:
        closed.chmod(0o700)

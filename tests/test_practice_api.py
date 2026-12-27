"""The practice API gives its listed results every time, and keeps its fault to itself."""

import itertools
import json
import random
from pathlib import Path

import httpx2
import pytest

from practice_api.fault_file import load_fault
from practice_api.launcher import PracticeApi
from practice_api.shop import create_shop

DEVELOPMENT = Path(__file__).parents[1] / "practice_api" / "cases" / "development"
FAULT_FILES = sorted(DEVELOPMENT.glob("*/fault.toml"))
CASE_1 = DEVELOPMENT / "case-001" / "fault.toml"


def by_name(file: Path) -> str:
    return file.parent.name


@pytest.fixture
def start(tmp_path):
    running = []

    def start_one(fault_file: Path = CASE_1) -> PracticeApi:
        running.append(PracticeApi(fault_file, tmp_path / f"requests-{len(running)}.jsonl"))
        return running[-1]

    yield start_one
    for api in running:
        api.stop()


def send(api, customer, method="GET", path="/orders", **parts):
    """One request with the customer's own token."""
    headers = {"authorization": f"Bearer {customer.token}", **parts.pop("headers", {})}
    with httpx2.Client(trust_env=False) as client:
        address = f"{api.address}/v1/customers/{customer.id}{path}"
        return client.request(method, address, headers=headers, **parts)


def send_with(api, customer, values: dict, method="GET", **parts):
    """The tested request, with these values in the request and on the server."""
    places = {"header": {}, "query": {}}
    for name, value in values.items():
        place, _, key = name.partition(".")
        if place == "setting":
            changed = send(api, customer, "PUT", f"/settings/{key}", json={"value": value})
            assert changed.json() == {"name": key, "value": value}
        else:
            places[place][key] = value
    return send(api, customer, method, headers=places["header"], params=places["query"], **parts)


def result(reply) -> tuple[int, str]:
    return reply.status_code, reply.json().get("code", "")


def test_there_are_faults_to_check():
    assert len(FAULT_FILES) >= 3


@pytest.mark.parametrize("file", FAULT_FILES, ids=by_name)
def test_the_expected_results_list_every_combination_once(file):
    fault = load_fault(file)
    values = [fault.differences[name] for name in fault.matters]
    every = [dict(zip(fault.matters, chosen, strict=True)) for chosen in itertools.product(*values)]
    listed = [row.when for row in fault.expected]

    def in_order(rows):
        return sorted(json.dumps(row, sort_keys=True) for row in rows)

    assert in_order(listed) == in_order(every)


@pytest.mark.parametrize("file", FAULT_FILES, ids=by_name)
def test_f9_every_combination_gives_its_listed_result_every_time(start, file):
    seed = 2026
    print(f"seed {seed}")
    rng = random.Random(seed)
    fault = load_fault(file)
    api = start(file)
    others = {n: v for n, v in fault.differences.items() if n not in fault.matters}
    for customer in (fault.customers.working, fault.customers.failing):
        for row in fault.expected * 4:
            unimportant = {name: rng.choice(values) for name, values in others.items()}
            reply = send_with(api, customer, {**unimportant, **row.when})
            assert result(reply) == (row.status, row.code), (row.when, unimportant)


@pytest.mark.parametrize("file", FAULT_FILES, ids=by_name)
def test_the_two_setups_start_as_working_and_failing(start, file):
    fault = load_fault(file)
    api = start(file)
    for position, customer in enumerate((fault.customers.working, fault.customers.failing)):
        in_request = {
            name: values[position]
            for name, values in fault.differences.items()
            if not name.startswith("setting.")
        }
        assert (send_with(api, customer, in_request).status_code == 200) == (position == 0)


def test_the_same_requests_give_the_same_replies(start):
    fault = load_fault(CASE_1)

    def replies():
        api = start()
        working, failing = fault.customers.working, fault.customers.failing
        sent = [
            send(api, working),
            send(api, failing),
            send(api, working, "POST", json={"item": "cup", "marker": "whodiffit-abc"}),
            send(api, working),
            send(api, working, "DELETE", "/orders/ord-2"),
            send(api, working, "GET", "/settings/region"),
        ]
        return [(reply.status_code, reply.headers.raw, reply.content) for reply in sent]

    assert replies() == replies()


def test_an_order_can_be_made_found_and_removed(start):
    api = start()
    customer = load_fault(CASE_1).customers.working
    made = send(api, customer, "POST", json={"item": "cup", "marker": "whodiffit-abc"})
    assert made.status_code == 201
    find = {"params": {"marker": "whodiffit-abc"}}
    order = {
        "id": "ord-2",
        "type": "order",
        "customer": customer.id,
        "item": "cup",
        "marker": "whodiffit-abc",
    }
    assert send(api, customer, **find).json() == {"orders": [order]}
    assert send(api, customer, "DELETE", "/orders/ord-2").status_code == 204
    assert send(api, customer, **find).json() == {"orders": []}
    assert result(send(api, customer, "DELETE", "/orders/ord-2")) == (404, "order_not_found")


def test_a_failing_request_makes_no_order(start):
    api = start()
    customer = load_fault(CASE_1).customers.failing
    refused = send(api, customer, "POST", json={"item": "cup", "marker": "whodiffit-abc"})
    assert result(refused) == (403, "permission_missing")
    assert send(api, customer, params={"marker": "whodiffit-abc"}).json() == {"orders": []}


def test_every_request_needs_the_customers_own_token(start):
    api = start()
    customers = load_fault(CASE_1).customers
    working, failing = customers.working, customers.failing
    crossed = {"authorization": f"Bearer {failing.token}"}
    for method, path in (
        ("GET", "/orders"),
        ("POST", "/orders"),
        ("DELETE", "/orders/ord-1"),
        ("GET", "/settings/region"),
        ("PUT", "/settings/region"),
    ):
        body = {"item": "cup", "value": "us"} if method in ("POST", "PUT") else None
        for headers, expected in (
            (crossed, (403, "wrong_customer")),
            ({"authorization": "Bearer unknown"}, (401, "invalid_token")),
            ({"authorization": ""}, (401, "invalid_token")),
        ):
            reply = send(api, working, method, path, headers=headers, json=body)
            assert result(reply) == expected, (method, path)
    assert send(api, working, path="/settings/region").json()["value"] == "eu"


def test_errors_are_json_with_a_status_a_code_and_a_message(start):
    api = start()
    customer = load_fault(CASE_1).customers.failing
    for reply in (
        send(api, customer),
        send(api, customer, path="/nothing"),
        send(api, customer, "PATCH"),
        send(api, customer, "POST", json={"marker": 1}),
        send(api, customer, path="/settings/unknown"),
    ):
        assert reply.json().keys() == {"status", "code", "message"}
        assert reply.json()["status"] == reply.status_code >= 400


def test_no_endpoint_shows_or_changes_the_fault(start, tmp_path):
    fault = load_fault(CASE_1)
    shop = create_shop(fault, fault.server_settings(), tmp_path / "unused.jsonl")
    customer = "/v1/customers/{customer}"
    assert {(m, route.path) for route in shop.routes for m in route.methods} == {
        ("GET", f"{customer}/orders"),
        ("POST", f"{customer}/orders"),
        ("DELETE", f"{customer}/orders/{{order}}"),
        ("GET", f"{customer}/settings/{{name}}"),
        ("PUT", f"{customer}/settings/{{name}}"),
    }

    before = CASE_1.read_bytes()
    api = start()
    for path in ("/", "/docs", "/redoc", "/openapi.json", "/fault", "/fault.toml", "/control"):
        for method in ("GET", "PUT", "POST"):
            with httpx2.Client(trust_env=False) as client:
                reply = client.request(method, api.address + path)
            assert reply.status_code == 404
            assert reply.json()["code"] == "not_available"
    assert CASE_1.read_bytes() == before


def test_the_program_that_started_it_can_change_a_setting_through_the_pipe(start):
    api = start()
    customer = load_fault(CASE_1).customers.failing
    assert send(api, customer).status_code == 403
    api.change_setting(customer.id, "orders_read", True)
    assert send(api, customer).status_code == 200
    assert [request["method"] for request in api.requests()] == ["GET", "GET"]
    with pytest.raises(RuntimeError):
        api.change_setting(customer.id, "unknown", True)


def test_true_and_1_are_different_values(start):
    api = start()
    customer = load_fault(CASE_1).customers.failing
    api.change_setting(customer.id, "orders_read", 0)
    assert send(api, customer).status_code == 200  # the rule names `false`, not `0`


def test_the_log_shows_every_request_as_it_was_sent(start):
    api = start()
    customer = load_fault(CASE_1).customers.working
    send(api, customer, params=[("a", "1"), ("a", "2")], headers={"X-Odd": "yes"})
    send(api, customer, "POST", "/no%20where", content=b"not json \xff")
    first, second = api.requests()
    assert (first["method"], first["path"], first["query"]) == (
        "GET",
        "/v1/customers/cust-1001/orders",
        "a=1&a=2",
    )
    assert ["x-odd", "yes"] in first["headers"]
    assert ["authorization", f"Bearer {customer.token}"] in first["headers"]
    assert second["path"].endswith("/no%20where")
    assert second["body"] == "not json \\xff"
    assert first["at"] <= second["at"]


def test_it_stops_when_the_pipe_closes(start):
    api = start()
    api.stop()
    assert api.process.returncode == 0
    with pytest.raises(httpx2.ConnectError):
        send(api, load_fault(CASE_1).customers.working)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('matters = ["setting.orders_read"]', 'matters = ["setting.unknown"]'),
        ('matters = ["setting.orders_read"]', "matters = []"),
        ('"query.currency"', '"cookie.currency"'),
        ("[[rules]]", "[[rule]]"),
    ],
)
def test_a_mistake_in_a_fault_file_stops_the_start(start, tmp_path, old, new):
    text = CASE_1.read_text()
    assert old in text
    wrong = tmp_path / "fault.toml"
    wrong.write_text(text.replace(old, new))
    with pytest.raises(RuntimeError, match="did not start"):
        start(wrong)

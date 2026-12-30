"""A made-up case folder that a test can change before it is written."""

import copy
import json
from pathlib import Path

import own_home  # noqa: F401  (gives a script a temporary home folder)

CASE = """
name = "Orders are refused for the second shop"
api = "Practice shop"
endpoint = "GET /v1/customers/{customer}/orders"
tested_request_changes = "nothing"
request_timeout_seconds = 5
unordered = ["/permissions"]
changes_every_run = ["/request/headers/x-sent-at"]

[targets.working]
address = "http://127.0.0.1:8000"
network = ["127.0.0.1"]
customer = "cust-1001"
ignores_capitals = false
credential = { name = "CUSTOMER_A_TOKEN" }

[targets.failing]
address = "http://127.0.0.1:8000"
network = ["127.0.0.1"]
customer = "cust-1002"
ignores_capitals = false
credential = { name = "CUSTOMER_B_TOKEN" }

[pass]
status = 200
exists = ["/orders"]

[failure]
status = 403
body = { "/code" = "permission_missing" }

[[changes]]
kind = "request"
path = "/request/headers/x-api-version"

[[changes]]
kind = "server"
path = "/settings/region"
setup = "failing"
check = { method = "GET", path = "/v1/customers/{customer}/settings/region" }
value_at = "/value"
apply = { method = "PUT", path = "/v1/customers/{customer}/settings/region", body = { value = "{value}" } }
undo = { method = "PUT", path = "/v1/customers/{customer}/settings/region", body = { value = "{value}" } }
audit_log = "Admin page, Audit log"
wait_seconds = 0
timeout_seconds = 5
most_checks = 2

[[changes]]
kind = "manual"
path = "/permissions/write"
setup = "failing"
check = { method = "GET", path = "/v1/customers/{customer}/settings/orders_write" }
value_at = "/value"
what_to_do = "Give the permission write to the customer in the admin page."
how_to_undo = "Remove the permission write in the admin page."
wait_seconds = 0
timeout_seconds = 5
most_checks = 2
"""  # noqa: E501

REQUEST = {
    "method": "GET",
    "path": "/v1/customers/{customer}/orders",
    "headers": {"X-Api-Version": "2026-06", "x-sent-at": "2026-01-01T10:00:00Z"},
}
WORKING = {
    "settings": {"region": "eu", "currency": "EUR"},
    "permissions": ["read", "write"],
    "request": REQUEST,
    "response": {"status": 200, "body": {"orders": []}},
}
FAILING = {
    "settings": {"region": "us", "currency": "EUR"},
    "permissions": ["read"],
    "request": {
        **REQUEST,
        "headers": {"x-api-version": "2025-01", "x-sent-at": "2026-01-02T11:30:00Z"},
    },
    "response": {"status": 403, "body": {"code": "permission_missing"}},
}


def write_case(folder: Path, case: str = CASE, working=None, failing=None) -> Path:
    folder.mkdir(exist_ok=True)
    (folder / "case.toml").write_text(case)
    (folder / "working.json").write_text(json.dumps(working or WORKING))
    (folder / "failing.json").write_text(json.dumps(failing or FAILING))
    return folder


def setups() -> tuple[dict, dict]:
    """Copies that a test may change."""
    return copy.deepcopy(WORKING), copy.deepcopy(FAILING)

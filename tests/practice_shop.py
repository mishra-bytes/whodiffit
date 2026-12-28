"""The practice API with a fault from the development cases, and changes that go wrong."""

import json
from pathlib import Path

import httpx2
from made_up_case import setups
from started_case import REGION

from practice_api.launcher import PracticeApi

FAULT = Path(__file__).parents[1] / "practice_api/cases/development/case-001/fault.toml"
ORDERS = "/v1/customers/{customer}/orders"

CREATED_ITEM = """
[created_item]
find = { method = "GET", path = "/v1/customers/{customer}/orders", query = { marker = "{marker}" } }
items_at = "/orders"
marker_at = "/marker"
type_at = "/type"
type = "order"
id_at = "/id"
customer_at = "/customer"
cleanup = { method = "DELETE", path = "/v1/customers/{customer}/orders/{id}" }
wait_seconds = 0
timeout_seconds = TIMEOUT
most_checks = 2
audit_log = "Admin page, Audit log"
SETTLING
"""
CREATING = ("tested", "find item", "remove item")  # what a test of such a request sends
SHORT = 0.3  # seconds a client waits for a reply that comes too late
LATE = 0.8


def practice_shop(folder: Path, *writes: tuple, fault: str = "") -> PracticeApi:
    """Each of `writes` is what one changing request does, and how late, such as ("late", 1)."""
    behaviours = [{"does": does, "seconds": seconds} for does, seconds in writes]
    listed = ", ".join(f'{{ does = "{b["does"]}", seconds = {b["seconds"]} }}' for b in behaviours)
    text = (fault or FAULT.read_text()).replace(
        "[customers]", f"writes = [{listed}]\n\n[customers]", 1
    )
    file = folder / "fault.toml"
    file.write_text(text)
    return PracticeApi(file, folder / "requests.jsonl")


def creating(settling: str = "longest_effect_seconds = 0", timeout: float = 5) -> dict:
    """The options of a started case whose tested request creates an order."""
    pair = setups()
    for setup in pair:
        setup["request"] |= {"method": "POST", "body": {"item": "mug", "marker": "{marker}"}}
    item = CREATED_ITEM.replace("TIMEOUT", str(timeout)).replace("SETTLING", settling)

    def change(text: str) -> str:
        text = text.replace('changes = "nothing"', 'changes = "creates an item"')
        return text.replace("[pass]", f"{item}\n[pass]", 1).replace(
            'status = 200\nexists = ["/orders"]', 'status = 201\nexists = ["/id"]'
        )

    pair[0]["response"] = {"status": 201, "body": {"id": "ord-1"}}
    return {"working": pair[0], "failing": pair[1], "change": change}


def region_of(api: PracticeApi) -> str:
    """What the API really has now."""
    with httpx2.Client(trust_env=False) as client:
        reply = client.get(
            f"{api.address}/v1/customers/cust-1002/settings/region",
            headers={"authorization": "Bearer made-up-token-for-1002"},
        )
    return json.loads(reply.text)["value"]


def allowed_to_create(folder, *writes):
    """The failing customer may create orders too, so that every reading makes one."""
    text = FAULT.read_text()
    text = text.replace(
        '"setting.orders_read" = [true, false]', '"setting.orders_read" = [true, true]'
    )
    return practice_shop(folder, *writes, fault=text)


def change_region(started) -> bool:
    test = started.approve_region()
    started.changes.hold("failing", [REGION])
    return started.changes.make(test, "failing", REGION)


def states(started) -> list[str]:
    return [change["state"] for change in started.database.select("changes")]


def settled_by(started) -> list[str]:
    changes = started.database.select("changes")
    return [json.loads(c["settled_by"].text)["by"] for c in changes if c["settled_by"]]

"""The shop service: the endpoints in docs/TESTING.md section 4.1, and a log of every request."""

import asyncio
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, JsonValue
from starlette.exceptions import HTTPException as AnyHTTPException

from practice_api.fault_file import MISSING, Fault, Write, same


class NewOrder(BaseModel):
    model_config = ConfigDict(extra="allow")
    item: str
    marker: str | None = None


class NewValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: JsonValue


def refuse(status: int, code: str, message: str, **headers: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message}, headers)


def create_shop(fault: Fault, settings: dict[str, dict[str, JsonValue]], log_file: Path) -> FastAPI:
    """`settings` is shared with the control pipe, which may change it."""
    customer_of = {c.token: c.id for c in (fault.customers.working, fault.customers.failing)}
    orders = {
        customer: {"ord-1": {"id": "ord-1", "type": "order", "customer": customer, "item": "mug"}}
        for customer in settings
    }
    orders_made = 1
    writes = iter(fault.writes)
    hidden = fault.server_settings("hidden")
    tested_requests = 0
    log = log_file.open("a", encoding="utf-8", buffering=1)

    # The automatic pages would describe the endpoints, and a slash redirect would hide a mistake.
    shop = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)

    @shop.middleware("http")
    async def write_log(request: Request, call_next):
        """Save the request as it arrived, before anything is done with it."""
        body = await request.body()
        line = {
            "at": time.time(),
            "method": request.method,
            "path": request.scope["raw_path"].decode("latin-1"),
            "query": request.scope["query_string"].decode("latin-1"),
            "headers": [[k.decode("latin-1"), v.decode("latin-1")] for k, v in request.headers.raw],
            "body": body.decode("utf-8", "backslashreplace"),
        }
        log.write(json.dumps(line) + "\n")
        return await call_next(request)

    @shop.exception_handler(AnyHTTPException)
    async def show_error(request: Request, error: AnyHTTPException):
        known = error.detail
        if not isinstance(known, dict):
            known = {"code": "not_available", "message": "There is no such endpoint."}
        return JSONResponse(
            {"status": error.status_code, **known}, error.status_code, error.headers
        )

    @shop.exception_handler(RequestValidationError)
    async def show_invalid(request: Request, error: RequestValidationError):
        message = "The request body is not valid."
        return JSONResponse({"status": 422, "code": "invalid_request", "message": message}, 422)

    async def signed_in(customer: str, request: Request) -> str:
        kind, _, token = request.headers.get("authorization", "").partition(" ")
        if kind != "Bearer" or token not in customer_of:
            raise refuse(401, "invalid_token", "The token is missing or not valid.")
        if customer_of[token] != customer:
            raise refuse(403, "wrong_customer", "The token belongs to another customer.")
        return customer

    Customer = Annotated[str, Depends(signed_in)]

    async def apply_fault(customer: str, request: Request, body: dict[str, JsonValue]) -> None:
        nonlocal tested_requests
        answer = fault.answer(tested_requests)
        tested_requests += 1

        def value(name: str) -> JsonValue:
            place, _, key = name.partition(".")
            source = {
                "header": request.headers,
                "query": request.query_params,
                "body": body,
                "setting": settings[customer],
                "hidden": hidden[customer],
            }[place]
            if place == "body":
                *outer, key = key.split(".")
                for part in outer:
                    source = source.get(part)
                    source = source if isinstance(source, dict) else {}
            return source.get(key, MISSING)

        match answer.gives:
            case "works":
                return
            case "unclear":
                raise refuse(503, "try_again", "Something went wrong. Try again.")
            case "rate limit":
                wait = f"{answer.seconds:g}"
                raise refuse(
                    429, "too_many_requests", "Too many requests.", **{"retry-after": wait}
                )
            case "redirect":
                raise refuse(302, "moved", "Moved.", location="http://127.0.0.1:1/elsewhere")
            case "too large":
                raise refuse(500, "internal_error", "x" * 6_000_000)
            case "fails":
                error = next(rule for rule in fault.rules if rule.code)
                raise refuse(error.status, error.code, error.message)
            case "slow":
                await asyncio.sleep(answer.seconds)
        for rule in fault.rules:
            if all(same(value(name), wanted) for name, wanted in rule.when.items()):
                if rule.code:
                    raise refuse(rule.status, rule.code, rule.message)
                return

    async def carry_out(change: Callable[[], None]) -> None:
        """Make a change in the way that the fault file says."""
        write = next(writes, Write(does="normal"))
        later = asyncio.get_running_loop().call_later
        if write.does == "slow":
            later(write.seconds, change)
        elif write.does in ("normal", "lost reply", "error but done"):
            change()
        if write.does in ("lost reply", "late", "never"):
            # A client that gives up closes the connection. The server goes on.
            if write.does == "late":
                later(write.seconds, change)
            await asyncio.sleep(write.seconds)
        if write.does in ("refused", "error but done"):
            raise refuse(500, "internal_error", "Something went wrong.")

    @shop.get("/v1/customers/{customer}/orders")
    async def list_orders(customer: Customer, request: Request, marker: str | None = None):
        found = list(orders[customer].values())
        if marker is not None:  # looking for a created item, which is not the tested request
            return {"orders": [order for order in found if order.get("marker") == marker]}
        await apply_fault(customer, request, {})
        return {"orders": found}

    @shop.post("/v1/customers/{customer}/orders", status_code=201)
    async def create_order(customer: Customer, request: Request, order: NewOrder):
        nonlocal orders_made
        await apply_fault(customer, request, order.model_dump(exclude_unset=True))
        orders_made += 1
        made = {
            "id": f"ord-{orders_made}",
            "type": "order",
            "customer": customer,
            "item": order.item,
            "marker": order.marker,
        }
        await carry_out(lambda: orders[customer].update({made["id"]: made}))
        return made

    @shop.delete("/v1/customers/{customer}/orders/{order}", status_code=204)
    async def delete_order(customer: Customer, order: str) -> None:
        if order not in orders[customer]:
            raise refuse(404, "order_not_found", "There is no such order.")
        await carry_out(lambda: orders[customer].pop(order, None))

    @shop.get("/v1/customers/{customer}/settings/{name}")
    async def read_setting(customer: Customer, name: str):
        if name not in settings[customer]:
            raise refuse(404, "setting_not_found", "There is no such setting.")
        return {"name": name, "value": settings[customer][name]}

    @shop.put("/v1/customers/{customer}/settings/{name}")
    async def change_setting(customer: Customer, name: str, new: NewValue):
        await read_setting(customer, name)
        await carry_out(lambda: settings[customer].update({name: new.value}))
        return {"name": name, "value": new.value}

    return shop

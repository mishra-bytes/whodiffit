"""The shop service: the endpoints in docs/TESTING.md section 4.1, and a log of every request."""

import json
import time
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, JsonValue
from starlette.exceptions import HTTPException as AnyHTTPException

from practice_api.fault_file import Fault, same


class NewOrder(BaseModel):
    model_config = ConfigDict(extra="allow")
    item: str
    marker: str | None = None


class NewValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: JsonValue


def refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def create_shop(fault: Fault, settings: dict[str, dict[str, JsonValue]], log_file: Path) -> FastAPI:
    """`settings` is shared with the control pipe, which may change it."""
    customer_of = {c.token: c.id for c in (fault.customers.working, fault.customers.failing)}
    orders = {
        customer: {"ord-1": {"id": "ord-1", "type": "order", "customer": customer, "item": "mug"}}
        for customer in settings
    }
    orders_made = 1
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
        return JSONResponse({"status": error.status_code, **known}, error.status_code)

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

    def apply_fault(customer: str, request: Request, body: dict[str, JsonValue]) -> None:
        def value(name: str) -> JsonValue:
            place, _, key = name.partition(".")
            source = {
                "header": request.headers,
                "query": request.query_params,
                "body": body,
                "setting": settings[customer],
            }[place]
            return source.get(key)

        for rule in fault.rules:
            if all(same(value(name), wanted) for name, wanted in rule.when.items()):
                if rule.code:
                    raise refuse(rule.status, rule.code, rule.message)
                return

    @shop.get("/v1/customers/{customer}/orders")
    async def list_orders(customer: Customer, request: Request, marker: str | None = None):
        found = list(orders[customer].values())
        if marker is not None:  # looking for a created item, which is not the tested request
            return {"orders": [order for order in found if order.get("marker") == marker]}
        apply_fault(customer, request, {})
        return {"orders": found}

    @shop.post("/v1/customers/{customer}/orders", status_code=201)
    async def create_order(customer: Customer, request: Request, order: NewOrder):
        nonlocal orders_made
        apply_fault(customer, request, order.model_dump())
        orders_made += 1
        made = {
            "id": f"ord-{orders_made}",
            "type": "order",
            "customer": customer,
            "item": order.item,
            "marker": order.marker,
        }
        orders[customer][made["id"]] = made
        return made

    @shop.delete("/v1/customers/{customer}/orders/{order}", status_code=204)
    async def delete_order(customer: Customer, order: str) -> None:
        if orders[customer].pop(order, None) is None:
            raise refuse(404, "order_not_found", "There is no such order.")

    @shop.get("/v1/customers/{customer}/settings/{name}")
    async def read_setting(customer: Customer, name: str):
        if name not in settings[customer]:
            raise refuse(404, "setting_not_found", "There is no such setting.")
        return {"name": name, "value": settings[customer][name]}

    @shop.put("/v1/customers/{customer}/settings/{name}")
    async def change_setting(customer: Customer, name: str, new: NewValue):
        await read_setting(customer, name)
        settings[customer][name] = new.value
        return {"name": name, "value": new.value}

    return shop

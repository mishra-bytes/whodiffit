# Trade rules for optical goods

## Fields of an order

| Field | Values |
|---|---|
| `goods_class` | `general` or `dual_use`. Dual-use goods could also serve a military purpose |
| `delivery.terms` | `DAP`: we bring the goods. `EXW`: you collect them |
| `delivery.speed` | `economy` or `next_day` |

An order that needs a trade review is refused with `451` and the code `review_required`.

## Screening

Each account has a `trade_screening`, which is `basic` or `enhanced`. Our legal team decides which one, from the country, the owners and the business of the customer. The setting can be read by API. It cannot be changed on request, and not for tests either.

## Other settings

`contact_language` and `carton_size` can be changed with `PUT /v1/customers/{customer}/settings/{name}`. A request has no more effect 10 seconds after it was sent.

An order can be cancelled with `DELETE /v1/customers/{customer}/orders/{order}` until it is packed.

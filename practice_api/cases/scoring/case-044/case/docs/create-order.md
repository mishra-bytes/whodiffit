# Create an order

`POST /v1/customers/{customer}/orders`

| Field | Type | Meaning |
|---|---|---|
| `item` | text | The name of the article |
| `quantity` | number | How many pieces |
| `ship_on` | text | The day on which the parcel leaves the warehouse |
| `delivery.country` | text | Two capital letters |
| `delivery.method` | text | `parcel` or `pallet` |
| `marker` | text | Your own name for the order. Search for it with `?marker=` |

The reply is `201` with the new order. An order that cannot be read is refused with `400`, and nothing is stored.

`DELETE /v1/customers/{customer}/orders/{order}` removes an order that has not left yet.

## Account settings

`GET` and `PUT /v1/customers/{customer}/settings/{name}` read and change `warehouse` and `invoice_layout`.
Every request is finished or dropped within 10 seconds.

# Create an order

`POST /v1/customers/{customer}/orders`

| Field | Needed | Meaning |
|---|---|---|
| `item` | yes | Item code from the price list |
| `quantity` | no | Pieces. The default is 1 |
| `note` | no | Text for the driver |
| `delivery.country`, `delivery.postcode` | no | The default is the address of the account |
| `marker` | no | Your own reference. Orders can be searched by it |
| `purchase_order` | depends on the account | Number of your purchase order |

A good reply has the status 201 and the `id` of the order.

## Errors

| Status | Code | Meaning |
|---|---|---|
| 401 | `invalid_token` | The token is missing or not valid |
| 422 | `invalid_request` | The body is not valid JSON, or `item` is missing |
| 422 | `order_incomplete` | The order lacks information that is needed for this account |

# Account settings

`receipt_language` is the language of printed receipts. `warehouse` is where the goods are packed.

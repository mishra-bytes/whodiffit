# Create an order

`POST /v1/customers/{customer}/orders`

| Field | Needed | Meaning |
|---|---|---|
| `item` | Yes | What is ordered |
| `delivery` | Yes | Where it goes. `country` is a code with two letters, such as `DE`. |
| `gift_wrap` | No | `true` or `false` |
| `marker` | No | Your own name for the order, to find it again |

`order_not_accepted` means that the order was understood, but something in it cannot be used.

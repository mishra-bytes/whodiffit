# Stock and reservations

When an order is created with `POST /v1/customers/{customer}/orders`, its pieces are taken from a pool and kept for a while.

| Field in the order | Meaning |
|---|---|
| `quantity` | The number of pieces |
| `reserve` | `partial`: missing pieces follow later. `all_or_nothing`: only the full number is accepted |
| `hold_minutes` | How long the pieces are kept until the order is paid, 5 to 240 |

`stock_pool` is a setting of the shop:

- `own`: pieces are put aside for this shop only.
- `shared`: all shops with this setting take pieces from the same pool. What one shop gives back can be used by the others.

`low_stock_mail` sends a mail when fewer than 20 pieces are left.

Settings are changed with `PUT /v1/customers/{customer}/settings/{name}`. `DELETE /v1/customers/{customer}/orders/{order}` cancels an order and gives its pieces back at once. Each request ends within 10 seconds.

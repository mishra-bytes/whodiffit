# Orders

`GET /v1/customers/{customer}/orders` returns the orders of one customer.

| Part | Meaning |
|---|---|
| `currency` | Prices are converted to this currency. The default is `EUR`. |
| `x-api-version` | The version of the API, as a year and a month. A version works for at least two years. |

## Permissions

An administrator gives each customer its permissions, such as `orders_read` and `stock_read`. New customers start without any.

## Errors

| Code | Meaning |
|---|---|
| `invalid_token` | The token is missing or not valid |
| `permission_missing` | The token is valid, but the customer has no access to this part of the API |

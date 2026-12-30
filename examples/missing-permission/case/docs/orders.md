# Orders

`GET /v1/customers/{customer}/orders` returns the orders of one customer.

Prices are converted to `currency`. The default is `EUR`.

An administrator gives each customer its permissions, such as `orders_read`. New customers start without any.

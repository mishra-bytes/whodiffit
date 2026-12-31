# The gateway

Every request passes the gateway. It then goes to the services that are needed, such as `orders` and `pricing`.

`gateway_mode` is a setting of each dealer:

- `strict`: the gateway reads the scopes of the dealer first.
- `relay`: the gateway passes the request on at once. This is a few milliseconds faster, and dealers with many small requests like it.

`price_refresh_minutes` says how long a price may be reused: 15, 30 or 60.

With the header `x-trace: on`, each step is written to the gateway log with a trace number.

# Scopes

A dealer has scopes, such as `partner_prices` and `stock_levels`. Scopes and settings are read and changed with `GET` and `PUT /v1/customers/{customer}/settings/{name}`, by a dealer manager. A change works at once, and never later than 10 seconds after the request.

# Prices

`price_date` is the day whose prices are used for the request. It can be up to one year back.

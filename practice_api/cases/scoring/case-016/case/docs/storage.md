# Storage of orders

Each account has a `storage_tier`.

- `fast` keeps all orders ready. Most accounts use it.
- `economy` costs less. Orders are read from slower disks, so replies take longer.

The tier can be changed at any time with `PUT /v1/customers/{customer}/settings/storage_tier`. Nothing is lost, and it works at once.

`retention_months` says how long orders are kept. A shorter time deletes the older orders for good.

A change of a setting is finished or dropped within 10 seconds.

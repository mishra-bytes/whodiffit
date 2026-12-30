# What changed in the API

## 2026-06

- Orders can be listed in every region.
- `orders_read` can be `all` or `own`. With `own`, orders of other sellers are left out of the list.

## 2025-09

- A webhook is sent when an order is paid.

## 2025-01

- New: list the orders of a customer. The first region is `eu`. Others follow in later versions.
- `currency` can be `EUR`, `USD` or `GBP`.

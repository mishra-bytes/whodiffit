# Personal data in orders

## Purpose

Send `x-purpose` with each request.

| Purpose | Names of buyers |
|---|---|
| `fulfilment` | allowed |
| `statistics` | not allowed. Orders are released only if they hold no names |

## Masking

With the account setting `mask_names`, each name in an order is replaced by `***`.

## Data agreement

Each account has a data agreement with us. It is renewed every two years, and `data_agreement` shows
its status.

## Refused requests

451 `data_not_released`: the data of this customer is not released for this request.

# Currencies and prices

The API knows these currencies in all regions: `CHF`, `EUR`, `GBP`, `SEK` and `USD`.

## Price lists

| Price list | Since | Prices |
|---|---|---|
| `standard` | 2024 | One table with rates for all currencies |
| `legacy` | 2019 | Plain numbers, written by hand for each product |

Customers from before 2024 may still have a `legacy` list. Its currency was never saved.

## Errors

`currency_not_supported`: no price could be worked out in a currency.

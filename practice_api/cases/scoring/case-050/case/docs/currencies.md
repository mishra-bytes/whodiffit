# Currencies

Prices are kept in GBP. An order can ask for another currency in `price_in`: `DKK`, `EUR`, `NOK` or `SEK`.

- **Prepaid orders** (`payment = "prepaid"`) are converted at the rate of the card payment.
- **Orders on account** (`payment = "on_account"`) are invoiced at the end of the month.

`price_rounding` is `nearest` or `up` and is applied after the conversion.

## Fixed rates

Customers with the permission `fx_quotes` receive a rate that stays fixed for 30 days. The treasury team gives this permission after a check of the contract. It can also take it back. Both work at once.

# Requests

A request is finished or dropped within 10 seconds. `x-source` is only used in our statistics.

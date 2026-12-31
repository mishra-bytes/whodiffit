# Invoices

An invoice is prepared for each new order, before the order is stored.

## In the order

- `tax_number`: needed for business customers.
- `invoice.format`: `pdf` is sent by mail, `paper` is put into the box.

## In the account

- `customer_type`: `business` or `private`.
- `invoice_series`: the letters and digits in front of each invoice number. With the series `A26`, the first invoice is `A26-00001`.
- `shipping_day`: the day on which boxes leave.

These three are read with `GET` and changed with `PUT /v1/customers/{customer}/settings/{name}`. A change is made within 10 seconds or not at all.

An order that is removed with `DELETE /v1/customers/{customer}/orders/{order}` on the same day takes its invoice with it, and the number is used again.

# Placing an order

Send `POST /v1/customers/{customer}/orders` with a JSON body.

- `item`, text: the article.
- `quantity`, number: boxes.
- `priority`: `normal` or `high`. High priority is packed first.
- `reference`: your own purchase number. Letters, digits and dashes, up to 16 characters.
- `delivery.window`: `08-12` or `12-17`.
- `delivery.phone`: a number for the driver.
- `marker`: a name of your choice, to find the order again with `?marker=`.

Each order is validated before it is stored. An order that does not pass gets `422` with the code `validation_failed`. Nothing is stored then.

An order can be removed with `DELETE /v1/customers/{customer}/orders/{order}` until it is packed.

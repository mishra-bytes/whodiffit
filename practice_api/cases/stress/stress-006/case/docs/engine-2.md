# Moving to order engine 2 (note of November 2026)

Engine 2 reads requests more exactly than engine 1.

- `quantity`: a whole number. An account with `number_check` set to `strict` refuses text such as `"2"` with `invalid_quantity`. With `lenient` the text is read as a number.
- `express`: true for express delivery.
- `gift_message`: text printed on the gift card.
- `delivery.floor`: the floor of the delivery address.
- `delivery.pickup_point`: the ID of a pickup point, for orders that are collected there.
- `shop_country`: two letters.

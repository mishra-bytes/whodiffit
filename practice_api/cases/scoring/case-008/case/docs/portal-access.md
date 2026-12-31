# Access to a trade account

## Roles

Staff tools send the role of the person in `x-acting-role`.

| Role | Can do |
|---|---|
| `account-manager` | Everything in the account |
| `night-desk` | Contact data, opening hours, delivery notes |

## Identity check

A new trade account sends its company papers within 30 days. `identity_check` is `in_review` until
the compliance team has read them, and then `complete`. A review takes up to five working days.

## Locked orders

423 `orders_locked` means that the orders cannot be opened or changed at the moment.

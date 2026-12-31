# Theatre accounts

| Field | Meaning |
|---|---|
| `monthly_budget` | What the theatre plans to spend in a calendar month, in euros. The budget holder of the theatre enters it in the portal |
| `rush_orders` | Permission to order with `delivery` = `same_day` |
| `statement_by` | How the daily statement is sent: `post` or `mail` |

All three can be read with `GET /v1/customers/{customer}/settings/{name}`. `rush_orders` and `statement_by` can also be changed there, with `PUT`. A change is made within 10 seconds or not at all.

## Orders

- `delivery` is `standard` (two working days) or `same_day`.
- `x-ordered-by` names the department. It is printed on the parcel.
- An order can be removed with `DELETE` on the day it was placed. Its amount is then taken off the statement.

# Accounts

| Setting | Who changes it | Meaning |
|---|---|---|
| `depot` | you, by API | The depot that packs your orders: `zealand` or `jutland` |
| `catalogue` | you, by API | The range that you see: `hospital`, `clinic` or `dental` |
| `order_approver` | the administrator of the account, in the portal | The group that approves orders. New accounts start with `none` |

All of them can be read with `GET /v1/customers/{customer}/settings/{name}`.

A request that the API received is finished or dropped within 10 seconds.

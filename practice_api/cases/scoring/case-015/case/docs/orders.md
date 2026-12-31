# Orders

| Query | Values |
|---|---|
| `include` | `lines`, `tracking` |
| `status` | `open`, `packed`, `shipped` |
| `sort` | `newest`, `oldest` |
| `limit` | 1 to 100 |

Tracking comes from the partner carriers. We connect each account to them when the contract starts.

## Errors

| Status | Code | What to do |
|---|---|---|
| 400 | `invalid_query` | Check the values in the table above |
| 502 | `partner_error` | Try again later. If it stays, write to our support team |

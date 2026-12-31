# List orders

`GET /v1/customers/{customer}/orders`

| Query | Values | Default |
|---|---|---|
| `include` | `summary`, or a list of `lines` and `notes` | `summary` |
| `sort` | `newest` or `oldest` | `newest` |
| `page_size` | 1 to 250. Larger pages take longer to prepare | `100` |

The gateway ends a request after 30 seconds.

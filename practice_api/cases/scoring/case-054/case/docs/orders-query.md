# Orders: query and headers

| Name | Where | Meaning |
|---|---|---|
| `sort` | query | `newest` or `oldest`. The default is `newest` |
| `per_page` | query | Orders on one page. The default is 50 |
| `price_list` | query | Price list of the orders: `at-retail`, `se-retail`, `no-retail`, `dk-retail` |
| `channel` | query | Where the order came from, such as `web` or `marketplace` |
| `updated_since` | query | A day, such as `2026-05-01` |
| `include` | query | `lines`, or leave it out |
| `x-timezone` | header | Zone in which a day starts and ends |
| `x-connector`, `x-connector-version` | header | Name of your software, for our statistics |

If a value is not supported, the reply is 400 `unsupported_value`. The whole request is refused.

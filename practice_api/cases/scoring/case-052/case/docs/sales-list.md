# Sales list

`GET /v1/customers/{customer}/orders`

| Parameter | Meaning |
|---|---|
| `week` | A calendar week, such as `2026-W30` |
| `group_by` | `plant` or `day`. Decides the order of the list |
| `compare_with` | Optional. `last_year` adds the same week of the year before |

The settings `week_starts_on` (`monday` or `sunday`) and `show_vat` are for the pages of the app. Read them with `GET` and change them with `PUT /v1/customers/{customer}/settings/{name}`. A change is made within 10 seconds or not at all.

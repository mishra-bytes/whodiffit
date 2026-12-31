# Lists and exports

`GET /v1/customers/{customer}/orders?format=...`

| `format` | Use |
|---|---|
| `compact` | For screens and labels |
| `export` | For accounting. An export is always complete |

`columns` is `basic` or `all`.

## Handling

The header `prefer` says what to do with a record that does not fit the current form:

- `handling=strict`: stop with an error.
- `handling=lenient`: leave the record out and go on.

## Address book

The address book of a warehouse is `v2` or `v3`. New warehouses start with `v3`. An older warehouse is moved in the admin console, under *Data*, and can be moved back there. Nothing is lost in either direction.

## Other settings

`locale` and `label_size` can be changed with `PUT /v1/customers/{customer}/settings/{name}`. A change that was sent is finished or dropped within 10 seconds.

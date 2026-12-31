# Packing

| Field | Meaning |
|---|---|
| `depot` | The depot that you would like to pack the order |
| `fixed_depot` | `true`: only this depot may pack it, for example because you collect it there |
| `split_shipment` | `true`: the order may be sent in several parcels |

If the order cannot be packed, the reply is 409 `cannot_be_packed`. No order is made.

## Depot fallback

An account can have a `depot_fallback`:

- `off`: the order stays with the depot in the request
- `nearest`: if that depot cannot pack the order, the nearest other one does it

# Notices

- 2026-08-20: ferry-road packs on Saturdays again.
- 2026-09-01: old-tannery moves to a new building during September.

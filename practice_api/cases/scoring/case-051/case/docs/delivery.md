# Delivery

`delivery.method` is one of:

- `home`: to the door, on working days
- `locker`: to the parcel locker that is closest to `delivery.postcode`

If no carrier can take an order, the reply is 422 `delivery_not_offered`, and nothing is saved.

## Carrier plans

The setting `carrier_plan` decides which carriers are asked.

| Plan | Carriers |
|---|---|
| `basic` | Quillpost |
| `complete` | Quillpost, Marrow Freight, Tandem Couriers |

## Parcels

Gift wrap adds 2 cm on each side. A locker takes parcels up to 60 x 40 x 35 cm.

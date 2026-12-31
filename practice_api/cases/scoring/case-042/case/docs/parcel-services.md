# Parcel services

An order names one service in `parcel.service`.

| Service | Goes to | Heaviest parcel | Largest size |
|---|---|---|---|
| `standard` | the door | 31.5 kg | 120 x 60 x 60 cm |
| `letterbox` | the letterbox, nobody has to be at home | 2 kg | 35 x 25 x 3 cm |

The size is not checked when the order is placed. A parcel that does not fit comes back to the sender.

## Fields

- `parcel.weight`: the weight of the packed parcel, with everything in it.
- `parcel.unit`: `g` or `kg`.
- `x-bench`: where the parcel was packed. It is printed on the label.

An order can be removed with `DELETE` until the parcel is collected. It is gone within 10 seconds.

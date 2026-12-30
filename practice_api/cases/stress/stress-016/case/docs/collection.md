# Collection at the shop

A customer may ask to collect an order. The request names a day and a time.

- The time has an offset. The shop turns it into its own local time, using the setting `time_zone`.
- The local day and time must be inside the collection timetable. The setting `collection_timetable` says which one: `counter` (the shop counter) or `goods_gate` (for suppliers and trade buyers).
- To collect on the day of the order, `same_day_collection` must be switched on.

If the order cannot be collected then, the reply is `409 collection_not_possible`.

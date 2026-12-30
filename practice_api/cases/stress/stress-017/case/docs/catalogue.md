# The catalogue copy of a shop

Each shop keeps a copy of the catalogue. A night run fills it from a feed.

- `full`: every item of the catalogue.
- `delta`: only the items that changed in the last few days.

If `head_office_lookup` is on and an item is not in the copy, the shop asks head office for it.

Settings take a moment to work after a change.

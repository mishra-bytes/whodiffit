# Store views

A store view is one face of a shop, with its own range and prices. Every shop starts with the view `main`. More views are made in the shop editor, under *Views*.

Send the name of the view in the header `x-store-view`. The orders of that view are returned. A name that is not known gives `404` with the code `view_not_found`.

# Storefront

| `storefront` | Meaning |
|---|---|
| `draft` | The shop is being prepared. Visitors do not see it |
| `published` | Visitors see the shop |

`theme` sets colours and fonts: `slate`, `linen` or `night`.

Both can be changed at any time with `PUT /v1/customers/{customer}/settings/{name}`. A change works at once. A request that got no reply has no more effect after 15 seconds.

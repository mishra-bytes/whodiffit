# Stock

Each order in a list shows if its items are in stock. A customer can use one of two sources.

- `live`: the numbers come from the warehouse at the moment of the request.
- `snapshot`: the numbers come from a copy that is made once an hour.

`stock_not_ready` means that the numbers were not there when they were needed. You can try again.

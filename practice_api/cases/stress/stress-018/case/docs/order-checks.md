# Order checks

A shop can have its own program check or note each order.

- `hook_time` `before_order`: the order is made only if the program confirms it.
- `hook_time` `after_order`: the program is only told about an order that is made.
- If the program does not reply within `hook_wait_seconds`, the order is accepted.

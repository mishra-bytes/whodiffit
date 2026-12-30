# Sessions

A session keeps the filters of a list between two requests. `x-session` says how long: `short` is 5 minutes, and `long` is 30 days.

Sessions are kept on one node. After a node starts again, its sessions are gone.

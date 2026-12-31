# Reprinting the collection board

The cashier's receipt and the handoff scanner each carry a sequence number.
They count different events and can advance while the screens are offline.
The board is a joined copy, refreshed when the depot sends its next bundle.

The till puts the most recent receipt it has seen in `X-Sales-Floor`.
The locker puts its last scan in `X-Handoff-Floor`. Keep both numbers
on a reprint ticket so staff can tell which updates the ticket must include.

The narrow display uses twelve rows with the oldest first. The overhead
display fits twenty rows and puts the newest on top.

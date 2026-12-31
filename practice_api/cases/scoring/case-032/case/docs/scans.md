# Before printing a bin label

A scan reads the order index, runs the requested checks, then sorts and pages the resulting orders.
Lot verification and the returns ledger each require a separate pass. The scheduler runs these in sequence.
A prepared reconciliation can be reused while its short lease lasts.

The standard queue allows 500 ms for a scan. Extended allows 900 ms. Transport time is recorded separately.
Label stock is a printer preference. An update to this preference finishes within ten seconds.

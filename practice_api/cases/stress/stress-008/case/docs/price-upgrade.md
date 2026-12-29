# The price engine upgrade (note of November 2026)

Accounts are moved to price engine 2 one by one. A move cannot be taken back.

`x-compatibility: engine-1` sends a request to the old engine. For an account whose price data was moved, the old engine asks engine 2 for the prices.

# Listing orders

| Query | Values | Default |
|---|---|---|
| `status` | `open`, `closed`, `any` | `open` |
| `limit` | 1 to 500 | 50 |

Large pages take longer. Clients should wait at least 10 seconds for a reply.

## Closed orders

An order is closed when it is paid and delivered. Closed orders move to the archive after 30 days.

## Archive tiers

| `archive_tier` | Storage price | Meant for |
|---|---|---|
| `warm` | normal | Accounts that look at closed orders often |
| `cold` | low | Accounts that rarely need them |

The tier can be switched at any time. A switch is complete within 15 seconds.

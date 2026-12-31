# Privacy of customer data

Each access by helpdesk staff is written to the access journal of the customer.

- `x-access-reason` says why the data is opened. Known reasons are `customer-call`, `complaint` and
  `refund`. The reason appears in the journal.
- Customers decide in their profile whether the helpdesk may see their orders. New profiles start
  with `helpdesk_access` switched off.

A refused access gives 403 `access_denied`. For privacy the reply does not say more.

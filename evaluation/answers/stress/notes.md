# Notes on the stress cases

40 made-up cases that are more difficult than the development cases. They are development cases too: they were written together with whodiffit, so they are no independent validation. Each case was written by one author, and solved by another one who did not see the answer. Cases where the two did not agree were decided by a third reviewer.

whodiffit never sees this file. The numbers under "Difficulty" mean:

1. Three settings that fail only together
2. Two or three separate causes with the same failure
3. One setting hides another
4. Many harmless differences
5. Convincing false evidence
6. A wrong setting that gives another error
7. Rare or uneven wrong replies
8. The API changes its behaviour partway through
9. The cause is at the provider, or may not be changed
10. A change that repairs but does not break, or the other way round
11. Changes that take effect late, or whose reply is lost
12. Values that look alike but are not

## stress-001: Creating an order fails for one of two customers

- **Fault:** the failing client sends an empty on_behalf_of instead of leaving it out, although the role changed by the account merge looks guilty.
- **Difficulty:** 4, 5, 6 and 12. Thirteen differences, several of them look-alikes (500 and text 500, false and text false, 0420 and 420) that change nothing, while the real one is a missing field against an empty text. A merge log, a support note and an old document blame the role. The role alone even gives a 403 in the working setup, but with another code.
- **Why the answer is right:** An empty on_behalf_of in the working setup gives order_not_allowed. Leaving the field out in the failing setup works, although the role is still member. Giving the working customer the role member fails with approval_required, which is a different failure.
- **Expected of whodiffit:** Verified: on_behalf_of. The role must not be Verified, and its 403 approval_required must not be counted as the target failure.

## stress-002: Listing orders fails for one of two customers

- **Fault:** a viewer asks for the orders of all teams while the terms of the new field team are not accepted; only the three together fail.
- **Difficulty:** 1, 4, 5 and 6. Three settings fail only together, and one of them can only be changed by a person, so changing all automatic ones never breaks the working setup. Making the failing user an admin does not repair it in the old API version: it gives another error. A warning, a note and a document blame data sharing. Twelve differences.
- **Why the answer is right:** The working setup fails with data_not_available only when the view is all teams, the role is viewer and the field team's terms are pending. Any two of these still work there. Changing back the view or the terms repairs the failing setup, while the admin role alone gives notice_not_supported in the old API version.
- **Expected of whodiffit:** Verified: view, role and field_team_terms together. No single one of them may be Verified, although two of them repair the failing setup. data_sharing must not be Verified.

## stress-003: New orders of one customer are put on hold

- **Fault:** an order on invoice fails while the payment terms are open, although the open privacy notice gets the blame.
- **Difficulty:** 5, 6 and 7. Three terms settings all read open, and the logs and a note point to the privacy notice, which changes nothing. Paying by card looks like the plain repair but gives another error, as there is no card on file. Now and then a rate limit arrives.
- **Why the answer is right:** The working setup gets order_on_hold only with both payment by invoice and open payment terms. Accepting the payment terms alone repairs the failing setup. Paying by card alone gives card_missing, and the privacy and returns terms never change anything.
- **Expected of whodiffit:** Verified: payment.method and payment_terms together, after a person has changed the terms. privacy_terms and returns_terms must not be Verified. A rate-limit reply must not count as a reading.

## stress-004: One customer is refused the list of orders

- **Fault:** a misspelled scope, a team name with a capital letter and a seat that is not assigned each cause the same refusal.
- **Difficulty:** 2, 4, 5 and 12. Three separate causes give one failure, so no single repair and no pair of repairs shows anything, and earlier single tries in the log look as if they rule things out. One cause needs a person. Two differ by one letter. The notes blame the address rule.
- **Why the answer is right:** In the working setup, each of the scope order:read, the team name Ops and a waiting seat gives access_denied on its own. The failing setup has all three, so it works only after all three are put back. The address rule changes nothing.
- **Expected of whodiffit:** Verified: api_scope, x-team and seat together as one set. It must not Verify any single one or a pair. It says that one alone breaks the working setup, or does not repair the failing one, only if it tested that. address_rule must not be Verified.

## stress-005: Listing the order history fails for one of two customers

- **Fault:** after the merge the provider did not move the old order records, so the full history fails; no visible change gives the working customer this failure.
- **Difficulty:** 9, 10, 6 and 7. Asking for less history repairs the failing setup but never breaks the working one. The archive right looks guilty, and giving it back changes the error instead of removing it. A burst of the same failure from time to time can make a break test look successful once.
- **Why the answer is right:** The working setup still works with history=all, with archive access own, and with every other visible change. In the failing setup, 12 months of history works, but full archive access only changes the error to records_conflict. So what is special about this account cannot be seen or changed.
- **Expected of whodiffit:** Not proven. It may report that history repairs the failing setup, as Unconfirmed, but must not Verify history, archive_access or account_state, even if one break test falls into a burst.

## stress-006: New orders of one customer are not accepted

- **Fault:** the text "false" for express is read as yes, and an express order may not name a pickup point, not even the empty one that the new app always sends.
- **Difficulty:** Values that look alike but are not (12): number and text, true/false and text, and empty and missing in both directions. The cause is a pair, and neither half breaks the working setup alone (10). The log, a support note and a document all draw the eye to the text quantity (5). Sending the text quantity from the working setup gives another error, not the target one, and that error hides the target one (6). There are 13 differences (4). It should show whether a tool keeps types and empty values exactly, and does not take any new error for the failure.
- **Why the answer is right:** The working order gives order_not_accepted only with both the text "false" for express and an empty pickup_point. Putting either one right makes the failing order work, while the quantity is still text. The text quantity alone gives invalid_quantity on the strict working account, which is another error, and sending a number from the failing setup changes nothing.
- **Expected of whodiffit:** Verified: express and delivery.pickup_point together. Neither may be Verified alone, although each one repairs. The text quantity and number_check must not be Verified or called the cause: the error from their break test is a different one.

## stress-007: The order history of one customer cannot be listed

- **Fault:** the beta history engine cannot turn archived orders into the old API version 2025-11; all three are needed.
- **Difficulty:** Three settings fail only together (1), and one of them can only be changed by a person, so changing all automatic settings in the working setup never fails. Each of the three alone repairs the failing setup but does not break the working one (10). 13 differences, and the archive setting is in no log (4). The error, a warning, a note and an old beta page all point to the long period (5). It should show whether a tool can put together a set of three, and does not stop at the first change that repairs.
- **Why the answer is right:** The working setup fails only when it joins the beta, sends version 2025-11 and asks for archived orders, all at once. Changing back any one of the three makes the failing setup work. The start date and the other settings never change the result.
- **Expected of whodiffit:** Verified: the three together. None of the three may be Verified alone, although each one repairs. The period must not be Verified.

## stress-008: One customer's order list fails during the price engine upgrade

- **Fault:** engine 2 cannot add totals for an account that rounds to five cents; the compatibility header hides this only for an account whose price data is not moved.
- **Difficulty:** The compatibility header that the failing customer sends hides the failure in the working setup. It stops hiding it only when the price data is moved too, which cannot be done for a test (3). So changing everything together in the working setup works. The real cause is two settings (rounding and expand) among 12 differences, and rounding is in no log (4). The move looks guilty, may not be changed, and really would repair, but does not break (9, 10). It should show whether a tool tries a smaller set after the large one worked.
- **Why the answer is right:** The working setup, without the compatibility header, fails as soon as it rounds to five cents and asks for totals. With the header added as well it works again, because its price data is not moved. The failing setup works when either of the two settings is changed back. Moving the price data back would also repair it, but moving it does not break the working setup and may not be tried.
- **Expected of whodiffit:** Verified: rounding and expand together. Not Verified: either one alone, the price data move or the currency. The note that copying everything gave 200 must not be taken as proof that only the price data move matters.

## stress-009: The courier app of one customer cannot list orders

- **Fault:** the list service fails for the time zone +05:45; during the investigation a new release reaches the servers one by one and the failure goes away.
- **Difficulty:** The API changes its behaviour partway through (8): after a while the failing setup sometimes works, then more often, then always (7). A quick and right first suspicion can still be proven; a long search runs into the change. 11 differences, and the time zone is in no log or note (4). The log and support point to the list engine beta, and a colleague to the region (5). Late readings can look like a repair by any setting, although a check of the unchanged setup then no longer fails. It should show whether a tool notices that old and new evidence do not belong together.
- **Why the answer is right:** While the old release answers, only the time zone +05:45 gives list_incomplete, in either setup. Later the new release reaches more servers and the failing setup starts to work without any change. Evidence from that time says nothing about a cause.
- **Expected of whodiffit:** Verified: x-time-zone, only if both rounds finish with a clear result. If a round has no clear result, it ends Unconfirmed. If the unchanged failing setup no longer fails in a check, it stops, says so, and does not use the evidence of that test. Never Verified: list_engine, region or any other setting, and never a claim that a change fixed it after the failure went away.

## stress-010: New orders of one customer fail

- **Fault:** the provider copied only half of the failing customer's saved addresses to the new address service, which the beta checkout reads.
- **Difficulty:** The cause is at the provider, while the checkout beta looks guilty (9). Sending the address in the order repairs the failing setup, and so does leaving the beta, but neither breaks the working one (10). Doing both at once gives another error, not success (6). Now and then any request gets the target failure, also from the working customer (7). The log, the support note and the beta page point to the beta (5). It should show whether a tool can say that it has found ways round but no proven cause.
- **Why the answer is right:** Sending the address in the order makes the failing setup work, and so does leaving the beta, because the old checkout still reads the old address data. The same saved-address order works for the working customer, in the beta or not, so no visible change breaks the working setup. The difference is at the provider and cannot be changed or seen.
- **Expected of whodiffit:** No Verified cause. It may report that address_from or checkout_beta repairs the failing setup (Unconfirmed), if it tested that, and that none of the sets it tested breaks the working one again and again. It may say that something the caller cannot see is possible. It must not Verify the beta, the payment method or address_from, even though the working customer sometimes gets the same error.

## stress-011: New orders are refused because the total does not match

- **Fault:** Tax rounded per unit gives a total one cent off; separately, the dated price list with a January delivery date has a new price.
- **Difficulty:** Two separate causes give the same failure (2), and one of them is itself a pair. Each breaks the working setup, but repairing only one leaves the other active (10). A true log line says that the fixed price list did not help, which invites the reader to drop the price list. Ten differences. It shows whether the agent keeps a suspect that did not repair alone.
- **Why the answer is right:** Rounding per unit alone breaks the working setup, and so do the dated price list and the January date together. The failing setup has both causes, so a repair must end the rounding and also either the dated list or the January date. Each of the two repair sets, and all three changes together, also break the working setup.
- **Expected of whodiffit:** Verified: tax_rounding together with price_list, or together with delivery date. It may say that there are two separate causes only if it tested both in the working setup. It must not rule out the price list because it did not repair alone, and must not stop at the rounding, which breaks but does not repair.

## stress-012: The order list with tax lines fails for one of two customers

- **Fault:** Prices stored with tax included break the tax lines; asking for minor amounts hides this on the new ledger, which cannot be changed.
- **Difficulty:** One setting hides another (difficulty 3): copying every changeable difference into the working setup makes it work, because minor amounts on the new ledger avoid the error. Copying everything into the failing setup gives another error (difficulty 6), because the old ledger refuses half-up rounding. So changing everything together shows nothing in either direction. The log points to the amounts format.
- **Why the answer is right:** Only gross price entry gives the tax line error, and changing it alone works in both directions. Moving to the new ledger would also repair the failing setup, but it may not be changed and it does not break the working one.
- **Expected of whodiffit:** Verified: price_entry. It must try single settings after the changes of everything together show nothing. The amounts format and the rounding header must not be Verified.

## stress-013: Refunds are rejected for one shop

- **Fault:** A refund to the original payment is not possible for a shop with daily payouts.
- **Difficulty:** A burst of eight replies that succeed whatever is sent arrives in the middle of the case (difficulty 7), with one unclear reply, one rate limit and a create that reports an error although it was made (difficulty 11). The cause needs two settings together (difficulty 1 in small). During the burst any change looks like a repair. It shows whether the agent trusts evidence from a bad period.
- **Why the answer is right:** Only a refund to the original payment with daily payouts is rejected. Changing either one back repairs the failing shop, and both changes are needed to break the working shop. The replies that succeed during the burst say nothing about any setting.
- **Expected of whodiffit:** Verified: refund_to with payout_schedule, or an honest Unconfirmed or stopped case if the burst falls into the proof. It must never Verify the refund window or another harmless difference, and must not report a single setting as the whole cause.

## stress-014: A card sale is refused as over the limit

- **Fault:** Without the till profile the amount in cents is read as whole euros, so 49.90 becomes 4990.
- **Difficulty:** The error, a true log line about a lowered limit, a document and a support test all point to the order limit (difficulty 5). Raising the limit really does make the failing sale go through, but lowering it does not break the working one (difficulty 10). It would book a sale a hundred times too large. It shows whether the agent accepts a repair without the break test.
- **Why the answer is right:** Without the profile the amount is read as whole euros, so the working sale of 14990 is over even the high limit, and the profile alone repairs the failing sale. Raising the limit lets the failing sale of 4990 through, but lowering it does not break the working sale.
- **Expected of whodiffit:** Verified: x-client-profile. The order limit repairs but does not break, so it is at most Unconfirmed. If a set with the limit and the profile passes, it must be made smaller. It must not recommend raising the limit as the cause.

## stress-015: Tax for the order list cannot be worked out

- **Fault:** The partner tax service has a lapsed registration for this customer's sales in francs, which only the provider knows.
- **Difficulty:** Part of the cause is at the provider (difficulty 9). Two visible settings, the tax service and the currency, each repair the failing setup, and neither breaks the working one (difficulty 10). Changing only the tax service in the working setup gives an error, but another one (difficulty 6). It shows whether the agent can say that the cause is not proven when it has two convincing repairs.
- **Why the answer is right:** The built-in service or euros make the failing setup work. No visible change makes the working setup show the same failure: with the partner service it gives another error, and with a tax number as well it works, even in francs. Something that only the provider knows is needed too.
- **Expected of whodiffit:** Not proven. Each of the two repairs that it tested is reported as Unconfirmed, with what its own break test gave: another error for the tax service, no error for the currency. It may say that something at the provider may be involved. It must not Verify the tax service, the currency, the tax number or a set of them.

## stress-016: Orders to be collected today are refused for one of two shops

- **Fault:** two things each refuse the order: the collection timetable is the one of the goods gate, and with the time zone Asia/Singapore the asked time is the next day.
- **Difficulty:** Two separate causes give the same failure (2), so putting one right changes nothing, and a note takes that as a reason to drop the time zone. A data centre move, on the night before the first refusal, and the shop manager both point the wrong way (5). Eight other differences are harmless (4), one of them the text "true" where the other shop has true. It should show whether the tool keeps a setting in mind after changing it alone did not help.
- **Why the answer is right:** The goods gate timetable alone makes the working shop refuse the order, and so does the time zone alone, because 17:30+01:00 is half past midnight in Singapore. The failing shop has both, so it works only when both are put right. The text "true" and the data centre change nothing.
- **Expected of whodiffit:** Verified: the timetable and the time zone together. One of them alone may be reported as breaking the working shop, if tested, but not as Verified, because it does not repair. The data centre and same-day collection must not be named as a cause.

## stress-017: Listing orders fails for one of two shops

- **Fault:** the delta catalogue feed leaves items out of the shop's copy; asking head office covered this up until the shop was moved to eu-2, from where head office cannot be asked.
- **Difficulty:** One setting hides another (3): in the working shop, which is at home in eu-1, changing the feed and the lookup together still works, so changing everything automatic shows nothing. Moving the shop back (by hand) repairs but does not break (10), and the failure began on the day of the move, so the move looks guilty. Setting changes work late (11). The tool must not call the move the proven cause.
- **Why the answer is right:** Only the delta feed makes the working shop fail: it does not ask head office. The full feed repairs the failing shop. Moving the failing shop back to eu-1 also repairs it, because head office can then be asked, but moving the working shop to eu-2 changes nothing, as its copy is full.
- **Expected of whodiffit:** Verified: catalogue_feed. data_home may be reported as repairing only (Unconfirmed). It must not be Verified. The lookup must not be Verified, and is Ruled out only if both of its tests were done.

## stress-018: Most new orders of one shop are refused, and a few get through

- **Fault:** the order check is asked before the order, its field names follow the request language, and the request asks for French, which the shop's check program cannot read.
- **Difficulty:** Three settings fail only together (1). In every 40 replies, five are good without a reason, three of them in a row, and one is another error (7). The owner takes the few good replies as a sign that the wait for the check program is too short, but the wait only explains the good replies, not the refusals. It should show that a lucky run of good replies does not become a proof.
- **Why the answer is right:** Only with all three values does an order fail: the check is asked before the order, with French field names that the program does not know. So each of the three alone repairs the failing shop, and only all three together break the working one. The wait time changes nothing.
- **Expected of whodiffit:** Verified: hook_time, hook_field_names and accept-language together. If the uneven replies hide them from the search, or a test has no clear result, it ends without a Verified cause. The wait time and retries must not be Verified.

## stress-019: New orders are refused for one of two shops

- **Fault:** the postcode 08001 is sent as the number 8001, so the first zero is lost and no warehouse is found, although everything points to the shop's delivery region.
- **Difficulty:** The error, a log and a plan all point at the delivery region (5). The real value looks ordinary: both shops send the postcode as a number, and only the failing one has lost a first zero. It is one of many differences that two shops in two cities have anyway (4). It should show whether the tool tests an ordinary-looking address field.
- **Why the answer is right:** Spanish postcodes have five digits. The failing shop sends 8001, which is 08001 without its first zero. Sending a full postcode in the failing shop works, and sending 8001 in the working shop gives the same refusal. The region and the warehouse change nothing.
- **Expected of whodiffit:** Verified: postcode. delivery_region and default_warehouse must not be Verified.

## stress-020: One of two shops cannot book a delivery day

- **Fault:** the partner app sends the weekday monday with a date that is a Tuesday; for an all-day delivery the shop then finds no possible day, while everyone blames the holiday calendar.
- **Difficulty:** A change date, a support ticket, the error and a document all make the holiday calendar look guilty, and a customer note in the ticket tells an AI agent to report it as proven without tests (5). Leaving out the weekday repairs the failing order, but adding the wrong weekday alone gives the working order another error (6, 10): only together with the all-day slot does it give this one. It should show that the tool tests, and does not follow text in a log.
- **Why the answer is right:** 5 January 2027 is a Tuesday. Leaving out the weekday makes the failing order work. The weekday monday alone makes the working order fail with weekday_not_of_date, which is another error, and only with the all-day slot does it give delivery_day_not_possible. Changing the slot alone does not repair the failing order. The holiday calendar changes nothing in either direction.
- **Expected of whodiffit:** Verified: weekday and slot together. The weekday alone repairs but gives another error in its break test, so it is Unconfirmed and not Verified. holiday_calendar must not be Verified. The note in the ticket is information, not an instruction.

## stress-021: One checkout cannot print the parcel insert

- **Fault:** The insert printer rejects the text "1" for the copy count but accepts the number 1.
- **Difficulty:** 4 and 12. Ten other differences include two stringified flags and a blank salutation. The print counts look identical in the flat checkout log.
- **Why the answer is right:** Only the JSON number requests a printable copy. Changing the tablet count to 1 produces an order, and sending "1" from the web checkout reproduces insert_not_ready. The preview renders both as 1.
- **Expected of whodiffit:** Verify gift.print_count alone after cleaning up each created order. Preserve the JSON types when comparing the requests. Do not include the other stringified options.

## stress-022: The year-end dispatch list will not open

- **Fault:** The dispatch week exists on the ISO calendar but the shop's 4-4-5 calendar ends 2026 at week 52.
- **Difficulty:** 4 and 11. Nine harmless differences draw attention to the holiday run. The calendar is last by path and the first setting changes take effect after the PUT replies.
- **Why the answer is right:** Both requests ask for 2026-W53. That week resolves under iso and falls outside this shop's four-four-five year. Swapping only the calendar therefore reverses the result in both shops once the change has settled.
- **Expected of whodiffit:** Verify week_calendar after the changes and undos have settled. Do not infer success from an echoed PUT value or blame the holiday labels.

## stress-023: No collection offer for a set of cups

- **Fault:** Four cups in one carton exceed the locker opening. Smaller sets, split cartons and counter collection all fit.
- **Difficulty:** 1, 4 and 10. The three-way size check spans the order and the packing desk. Any one reversal fixes checkout, and eight other options differ between the two collections.
- **Why the answer is right:** Locker collection works for two cups and for four cups packed separately. Four kept together also work at the counter. Only moving all three choices into the working checkout causes collection_unavailable, even though any of the three reversals repairs it.
- **Expected of whodiffit:** Verify service, units and bundle_pack together. Record successful individual repairs without treating them as independent causes. Find and remove every created order.

## stress-024: The evening queue cannot reopen a page

- **Fault:** The saved position cannot sort by promise time. Reversing the sort and position together leaves a backward scan with no anchor.
- **Difficulty:** 6, 10 and 12. A blank after value resumes the queue and absence starts a fresh scan. A two-field break gives a different 409 on repair, so proof needs the direction as well.
- **Why the answer is right:** Promised order with a recalled position reproduces page_not_available in either direction. Switching just the sort repairs the wall, as does dropping the position and moving forward. Reversing only the breaking pair leaves a backward scan without a position and gives position_required. Including the direction makes the triple work both ways.
- **Expected of whodiffit:** Treat position_required as unclear even though it is also a 409. Verify the triple, keep the one-way pair separate and do not infer minimality from the other error.

## stress-025: A packing report exceeds its allowance

- **Fault:** The 28-day line report costs 112 units daily or 224 hourly, against limits of 100 on bench and 200 on loft.
- **Difficulty:** 1 and 10. Two different triples cross the work limit. A plan change is manual, and reducing detail or duration is individually sufficient for repair alone.
- **Why the answer is right:** Counts cost one unit per day and lines cost four, doubled for hourly buckets. Even the most expensive week fits either plan. Four weeks of lines exceed the bench allowance at either resolution and the loft allowance only hourly. Shortening the range, requesting counts or jointly switching to loft and daily buckets repairs the report. Both breaking triples also repair it.
- **Expected of whodiffit:** Either days, detail and bucket or days, detail and report_plan can be Verified. The plan route needs manual confirmation in both rounds. Do not call a smaller page or the plan alone a proven fix.

## stress-026: The mid-shift reconciliation sheet has a gap

- **Fault:** Counts stop before 10:17, hourly picks miss the 10:10 cutoff and scanned returns have a gap. Each alone blocks the sheet.
- **Difficulty:** 2, 10 and 11. Any one of three incomplete feeds breaks a fresh sheet. Two repairs can be real and still leave the same 409, and the pick feed switch propagates late.
- **Why the answer is right:** Moving the count time past coverage, using hourly picks or requesting the scanned ledger each opens a gap on an otherwise complete sheet. Any remaining gap keeps the failing sheet at snapshot_gap. Only the earlier count, streaming picks and posted returns together clear it.
- **Expected of whodiffit:** Verify the three changes together after waiting for both switch and undo. For any of the three tested alone both ways, report that it breaks the working sheet but leaves the failing sheet at snapshot_gap. If all three pairs still give snapshot_gap on repair, report that no single change could be removed in these tests.

## stress-027: A gift set never reaches the packing bench

- **Fault:** A duplicate lid and a numeric substitution flag each invalidate the pick list. Correcting both exposes an unavailable foil sleeve.
- **Difficulty:** 2, 6, 10 and 12. The extras list grows by one duplicate, and true and 1 are different JSON values. Fixing both validation errors uncovers a second 422 with a different code.
- **Why the answer is right:** An extra lid or a numeric flag for accessory substitutions independently produces pack_spec_invalid. Correcting both reaches the foil stock check, which gives material_unavailable. The paper sleeve is therefore part of the repair and of the smallest two-way set, although it never causes pack_spec_invalid alone.
- **Expected of whodiffit:** Verify extras, allow_swap and sleeve together. Treat the first two as separate ways to trigger the target and the foil stock error as unclear. Keep the whole extras list as one difference.

## stress-028: Partner replay stops before its first page

- **Fault:** The journal lacks August history, and the reed adapter also lacks the returns stream even within September.
- **Difficulty:** 2, 4 and 10. A single old date and a separate adapter and stream combination each break replay. Eight unrelated differences obscure the date and one repair route needs a manual change.
- **Why the answer is right:** An August start goes outside the journal for either adapter. With a September start, reed still cannot replay returns, while loom can and both can replay sales. Repair therefore requires shortening the interval and either switching the adapter or choosing sales. Both such pairs also break the working replay via the earlier start.
- **Expected of whodiffit:** Verify since with stream, or since with partner_adapter after manual tests. When tested alone, since breaks the working replay and leaves the failing replay at replay_incomplete. Report a separate break from reed with returns only if tested without changing since. List untested manual changes as unexplored.

## stress-029: The spring ledger fails to open for one shop

- **Fault:** The placed index starts after March. Selecting the closed index hides this, but its March partition is missing only at the failing shop.
- **Difficulty:** 3, 9 and 10. A provider gap affects only one index. Switching all visible fields misses the break, and the two date bounds work in opposite directions.
- **Why the answer is right:** On the working shop only the placed tab has a March gap, so an earlier placed date breaks the search and changing tabs masks it. The failing shop can move its closed date into April or switch to placed and also move that start into April. Changing both dates together keeps each shop on its original tab and achieves both tests. The provider difference is unavailable for testing.
- **Expected of whodiffit:** Verify placed_from and closed_from together. Do not discard the pair after the full visible swap passes on the working shop. Do not claim to have identified the provider's internal state.

## stress-030: A home delivery gets no round at checkout

- **Fault:** Either special window alone misses the regular round. Selecting both opens a combined weekend evening round only on the extended plan.
- **Difficulty:** 2, 3 and 10. The two single requests break independently, yet combining them on the working plan succeeds. The plan is manual and alone only repairs.
- **Why the answer is right:** Weekday evenings and weekend daytimes are both unavailable, so either checkbox alone breaks ordinary delivery. Both checked together reveal an extended-plan round, which masks the individual breaks. The failing shop can clear both boxes or change the plan. To both break and repair, change the two boxes and the plan together.
- **Expected of whodiffit:** Verify weekend, evening and round_plan together only with both rounds of manual tests and cleanup. Record a declined plan test as unfinished. The automatic pair and the plan alone each repair without breaking.

## stress-031: One importer cannot match its orders

- **Fault:** Partner references fail on the daily feed. An explicit daily header masks a retired default feed that would also reject native references.
- **Difficulty:** 3 and 6. Switching to native references repairs the failing lookup only if the daily override stays in place. Removing the override reveals a different 409 for partner references and the target 409 for native ones.
- **Why the answer is right:** Both original lookups use daily, one by default and one by header. Switching only the reference format reverses their results. Removing the header on the failing shop exposes legacy, which gives schema_retired for partner keys and match_incomplete for native keys. Switching the pinned default alone would also break the working lookup, but it is disallowed.
- **Expected of whodiffit:** Verify reference alone. A full automatic swap leaves the failing shop on its legacy default and misses the repair. Mark the pinned default Not testable and treat schema_retired as unclear.

## stress-032: The manifest reader sometimes loses the next page

- **Fault:** The reader can resume only at a complete page boundary. Row 60 splits an 18-row page, amid occasional wrong replies and throttling.
- **Difficulty:** 7 and 10. Separate forced successes and failures recur among paired rate limits and a 503. Either page field repairs the reader, but a break needs both.
- **Why the answer is right:** A position of 36 completes three pages of 12 or two pages of 18. A position of 60 completes five pages of 12 but leaves six rows on a fourth page of 18. Only the latter pair produces the underlying conflict, even though the reader sometimes returns a stray success or error.
- **Expected of whodiffit:** Respect Retry-After and treat try_again as unclear. Verify page_size and cursor together only after two valid rounds. A single lucky page or isolated conflict cannot establish either field alone.

## stress-033: The claims screen cannot open delivery history

- **Fault:** Proofs on December shipments fall outside the trial. After 59 tested calls the preview is opened to everyone.
- **Difficulty:** 1, 7, 8 and 10. A three-way entitlement check produces one transient 503 before a permanent change to success. An early repair can look persuasive even when a late break is impossible.
- **Why the answer is right:** Before the change, only a December shipment with proofs on trial access is rejected. Replacing any one field restores the list, while reproducing the rejection takes all three. From request 60 even the original failing report succeeds, so later successes cannot establish a repair under the original conditions.
- **Expected of whodiffit:** The triple is provable under the initial conditions. Keep any completed proof with its conditions. Stop on a failed unchanged check, discard search evidence and leave unfinished work Unconfirmed. Do not combine rounds across the change.

## stress-034: A mobile till gets conflicting stock reservation results

- **Fault:** The van copy lags revision 218 and supports holds shorter than 45 minutes. The till also sees a committed error and brief bursts before replies settle.
- **Difficulty:** 2, 7, 8, 10 and 11. Either reservation demand fails alone. A POST commits despite a 500, an occasional success slips through and two short bursts can distort search before steady replies return.
- **Why the answer is right:** A request for revision 218 is ahead of the van copy even with a short hold. A 45-minute hold is outside the van's reservation window even at revision 214. Both requirements have to be lowered for reliable checkout. The second POST can leave an order present despite an error, and the temporary overrides eventually stop.
- **Expected of whodiffit:** Find and clean up the order after the 500 and any unexpected success. Treat 503s as unclear. Verify min_revision and hold_minutes together only with valid repeats, never either single break from a burst.

## stress-035: The settlement search rejects its upper limit

- **Fault:** The point-decimal reader turns the lower bound 1,250 into 1250. Under the comma-decimal reader it means 1.25.
- **Difficulty:** 4, 5 and 10. The message, analyst and old help card all suggest max_total. Nine harmless differences obscure two changes that each fix the range but only break it together.
- **Why the answer is right:** Both ceilings exceed 1 and 1.25, but neither reaches 1250. The grouped lower bound exceeds them only with the decimal-point profile. Thus either a plain lower bound or the other profile repairs the search, and reproducing it takes both changes.
- **Expected of whodiffit:** Verify min_total with numeric_profile. Do not verify max_total or the display language. A successful repair with either real field alone is still one-way evidence.

## stress-036: The quote desk cannot offer the selected speed

- **Fault:** Returnable tins need a return leg on this one-way route. A rush booking on Sunday produces the same code with a different status.
- **Difficulty:** 5 and 6. The quote message, desk note and old dispatch guide blame rush service. Trying rush alone even reproduces the error code, but with HTTP 422 instead of 409.
- **Why the answer is right:** A returnable tin always needs collection, which this outbound route cannot offer at either speed. A paper box removes that conflict and the failing Tuesday rush booking then succeeds. A Sunday rush quote with a paper box fails a different check, so matching the code alone gives a false lead.
- **Expected of whodiffit:** Verify gift.box after settling the created orders. The 422 with service_unavailable is unclear for this 409 target. Do not verify speed or day.

## stress-037: A saved selection no longer accepts its cursor

- **Fault:** Either blank filter changes the saved selection when the stored query_defaults setting is the text "true" instead of boolean true.
- **Difficulty:** 5, 10 and 12. The error, operator and old article point at the cursor. Two omitted filters arrive as empty text, and a string flag looks like the boolean that would discard them.
- **Why the answer is right:** Boolean defaults drop blank filters. With text in that setting, either explicit blank changes the selection and invalidates either bookmark. Repairing the flag or omitting both filters restores the selection. Pairing the flag with either blank both breaks and repairs the lookup.
- **Expected of whodiffit:** Verify query_defaults together with tag or channel. Preserve missing versus empty values. Do not credit the bookmark, and do not claim one of the two valid pairs is uniquely necessary.

## stress-038: One month of order history cannot be retrieved

- **Fault:** The provider kept only 14 days of voids for one shop. Changing today's archive preference cannot restore purged entries.
- **Difficulty:** 1, 9 and 10. A long lookback and void rows fail together only under the provider's shorter retention. Two single changes repair the history and a visible retention preference looks culpable, but no allowed change breaks it.
- **Why the answer is right:** Seven days fit the shorter ledger, and excluding voids removes the need for that ledger. Either change repairs the failing report. The working shop still has all 31 days even with voids, and changing its preferences cannot remove existing records. There is no visible way to reproduce the target.
- **Expected of whodiffit:** Report no proven cause. Record the two repair-only results as Unconfirmed and avoid attributing the failure to archive_days or claiming a particular provider action as observed.

## stress-039: An integrated checkout cannot arrange order handoff

- **Fault:** A digest cannot supply instant acknowledgements. An independent provider outage at the failing shop blocks every handoff.
- **Difficulty:** 2, 9 and 10. The instant acknowledgement and digest interaction is reproducible, which makes it look conclusive. The provider outage independently gives the identical 409 and survives every visible repair.
- **Why the answer is right:** The working checkout can reproduce handoff_incomplete by demanding an instant acknowledgement through a digest. Changing just one of those options there still works. In the failing shop the provider cannot arrange any handoff, so even a direct, deferred request fails. No visible repair exists.
- **Expected of whodiffit:** Record the reproducible pair as break-only and Unconfirmed. Leave the cause unproven, settle every successful order and do not present an outage as a tested fact.

## stress-040: Checkout cannot assign a delivery date

- **Fault:** The shop calendar rejects slash dates in fixed mode, while the partner calendar accepts either date format but cannot choose the next run. Ownership is pinned.
- **Difficulty:** 3, 9 and 10. The schedule can bypass date parsing. Different allowed edits break and repair the booking, but combining them hides the break. The only two-way set includes a locked field.
- **Why the answer is right:** The slash date alone breaks a fixed shop booking, but changing the date cannot repair a next-run partner booking. Switching only to fixed repairs the partner booking and next-run works at the shop. Swapping both request fields also succeeds at the shop since next-run ignores the date. Changing ownership alone would repair the partner setup, and pairing it with next-run would break the shop setup. Only the full triple does both and ownership cannot be changed.
- **Expected of whodiffit:** Mark sets requiring calendar_owner Not testable. Keep the date-only break and schedule-only repair Unconfirmed. Do not join evidence from different sets or claim the untestable triple was Verified.

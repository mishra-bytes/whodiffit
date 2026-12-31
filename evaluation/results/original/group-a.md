**Only the 28 cases of author group A. The limits were for all 56 cases together.**

# Result of the scoring cases

2026-12-31. AI model: claude-haiku-5-5. 28 cases, 3 repeats with each version. All runs together cost $0.38 and took 490 minutes.

## Comparison

The share of correct diagnoses is the main comparison. Each range holds the middle 95% of 10,000 draws of the cases within their kinds (seed 20260707). A range that includes zero shows no clear difference.

| Difference | Version 3 minus version 1 | Version 3 minus version 2 |
| --- | --- | --- |
| Correct diagnosis | 10.7% (-2.4% to 23.8%) | 20.2% (4.8% to 36.9%) |
| Correct repair | 10.7% (-2.4% to 22.6%) | 16.7% (0.0% to 34.5%) |
| Diagnosis right, with extras | 0.0% (-3.6% to 4.8%) | 1.2% (-2.4% to 4.8%) |
| Repair right, with extras | 8.3% (-1.2% to 17.9%) | 8.3% (-3.6% to 20.2%) |
| Firm diagnosis | 46.4% (29.8% to 61.9%) | 10.7% (-1.2% to 23.8%) |
| Rightly no firm answer, of cases without proof | 0.0% (0.0% to 0.0%) | 0.0% (0.0% to 0.0%) |
| A correct Verified finding, of provable cases | not applicable | 12.5% (-1.4% to 27.8%) |
| First idea right | not applicable | not applicable |
| The search was used | not applicable | not applicable |
| Ideas suggested | not applicable | not applicable |
| Requests | 174.50 (122.43 to 231.15) | 46.89 (2.93 to 96.38) |
| AI calls | 9.44 (8.60 to 10.38) | 10.44 (9.60 to 11.38) |
| AI cost in dollars | 0.00278 (0.00239 to 0.00320) | 0.00367 (0.00326 to 0.00412) |
| Seconds | 163.27 (86.43 to 250.91) | 99.84 (46.81 to 160.95) |

## Averages

The runs of each case are averaged first, and then the cases.

| Measure | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Correct diagnosis | 70.2% (60.7% to 79.8%) | 60.7% (42.9% to 78.6%) | 81.0% (69.0% to 91.7%) |
| Correct repair | 66.7% (56.0% to 76.2%) | 60.7% (42.9% to 78.6%) | 77.4% (66.7% to 86.9%) |
| Diagnosis right, with extras | 4.8% (1.2% to 8.3%) | 3.6% (0.0% to 10.7%) | 4.8% (0.0% to 10.7%) |
| Repair right, with extras | 3.6% (0.0% to 7.1%) | 3.6% (0.0% to 10.7%) | 11.9% (3.6% to 21.4%) |
| Firm diagnosis | 14.3% (4.8% to 25.0%) | 50.0% (35.7% to 64.3%) | 60.7% (46.4% to 73.8%) |
| Rightly no firm answer, of cases without proof | 100.0% (100.0% to 100.0%) | 100.0% (100.0% to 100.0%) | 100.0% (100.0% to 100.0%) |
| A correct Verified finding, of provable cases | not applicable | 58.3% (41.7% to 75.0%) | 70.8% (54.2% to 86.1%) |
| First idea right | not applicable | not applicable | 46.4% (34.5% to 59.5%) |
| The search was used | not applicable | not applicable | 14.3% (10.7% to 17.9%) |
| Ideas suggested | not applicable | not applicable | 2.69 (2.30 to 3.12) |
| Requests | 33.18 (26.04 to 40.32) | 160.79 (130.89 to 191.50) | 207.68 (151.39 to 268.70) |
| AI calls | 1.00 (1.00 to 1.00) | 0.00 (0.00 to 0.00) | 10.44 (9.60 to 11.38) |
| AI cost in dollars | 0.00089 (0.00084 to 0.00095) | 0.00 (0.00 to 0.00) | 0.00367 (0.00326 to 0.00412) |
| Seconds | 41.17 (26.82 to 55.79) | 104.60 (56.42 to 159.98) | 204.44 (116.33 to 302.87) |

## Correct diagnoses for each kind of fault

There are only a few cases of each kind, so these are examples and not firm results.

| Kind | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| One cause | 91.7% | 75.0% | 100.0% |
| Combined causes | 8.3% | 50.0% | 75.0% |
| Independent causes | 100.0% | 75.0% | 83.3% |
| One setting hiding another | 58.3% | 75.0% | 91.7% |
| Intermittent failure | 83.3% | 25.0% | 66.7% |
| Misleading obvious cause | 83.3% | 50.0% | 83.3% |
| Cannot be proven | 66.7% | 75.0% | 66.7% |

## Verified findings

Every cause labelled Verified counts, not only the final one. A single AI prompt runs no tests, so it has none.

| Version | Verified | False | False share | Cases with a false one | Wrong “could not be removed” |
| --- | --- | --- | --- | --- | --- |
| 2. Search without AI | 42 | 0 | 0.0% | 0 | 0 |
| 3. whodiffit | 68 | 0 | 0.0% | 0 | 0 |

No false result was seen. This does not mean that they are impossible.

In the runs of version 3, the agent named a correct Verified cause 51 times, and the search found one 0 times. In 33 runs there was none.

## The runs

- Version 2 stopped early at case-002, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-002, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-003, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-006, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-006, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-015, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-023, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-023, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-029, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-029, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-038, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 1: There are not enough requests left to undo this change.
- Version 2 stopped early at case-048, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-048, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-050, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 1: There are not enough requests left to undo this change.
- Version 2 stopped early at case-053, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-053, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-002, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-002, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-003, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-004, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-006, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-006, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-023, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-023, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-029, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-029, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-036, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-038, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-048, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-048, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-050, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 2: There are not enough requests left to undo this change.
- Version 3 stopped early at case-052, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-053, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-053, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-002, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-002, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-003, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-006, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-006, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-023, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-029, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-029, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-038, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-048, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-048, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-050, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-052, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-053, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-053, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Tokens of version 1: 336 input, 90,953 output, 235,332 stored_5_minutes.
- Tokens of version 3: 1,934 input, 266,990 output, 5,581,385 reused, 949,630 stored_5_minutes.

## What these cases can show

- The set is designed to show fairly large differences between versions. Smaller ones may not be visible.
- How well it shows a difference of 25 points depends on how often two versions disagree on the same case. In a simple yes-or-no calculation, the chance of finding it is about 71% if they disagree on half of the cases, and about 53% if they disagree on three quarters.
- If no false Verified result appears in 56 cases, the true rate for cases like these could still be about 5%. With 15 cases it could be 18%.
- The cases are made up and chosen by us. They are not a random sample of real failures, so these numbers say nothing about the error rate on real APIs.

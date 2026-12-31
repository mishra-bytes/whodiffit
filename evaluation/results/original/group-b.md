**Only the 28 cases of author group B. The limits were for all 56 cases together.**

# Result of the scoring cases

2026-12-31. AI model: claude-haiku-5-5. 28 cases, 3 repeats with each version. All runs together cost $0.35 and took at most 328 minutes.

## Comparison

The share of correct diagnoses is the main comparison. Each range holds the middle 95% of 10,000 draws of the cases within their kinds (seed 20260707). A range that includes zero shows no clear difference.

| Difference | Version 3 minus version 1 | Version 3 minus version 2 |
| --- | --- | --- |
| Correct diagnosis | 1.2% (-11.9% to 13.1%) | 11.9% (-4.8% to 28.6%) |
| Correct repair | 6.0% (-3.6% to 15.5%) | 11.9% (-4.8% to 29.8%) |
| Diagnosis right, with extras | 0.0% (-6.0% to 7.1%) | 4.8% (0.0% to 11.9%) |
| Repair right, with extras | 6.0% (0.0% to 13.1%) | 7.1% (1.2% to 14.3%) |
| Firm diagnosis | 35.7% (17.9% to 53.6%) | 4.8% (-7.1% to 16.7%) |
| Rightly no firm answer, of cases without proof | 16.7% (0.0% to 33.3%) | 0.0% (0.0% to 0.0%) |
| A correct Verified finding, of provable cases | not applicable | 5.6% (-8.3% to 19.4%) |
| First idea right | not applicable | not applicable |
| The search was used | not applicable | not applicable |
| Ideas suggested | not applicable | not applicable |
| Requests | 108.17 (70.35 to 150.14) | 5.06 (-34.70 to 46.73) |
| AI calls | 8.61 (7.73 to 9.60) | 9.61 (8.73 to 10.60) |
| AI cost in dollars | 0.00240 (0.00206 to 0.00280) | 0.00326 (0.00292 to 0.00367) |
| Seconds | 97.67 (31.79 to 174.34) | 67.61 (19.89 to 121.24) |

## Averages

The runs of each case are averaged first, and then the cases.

| Measure | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Correct diagnosis | 78.6% (69.0% to 88.1%) | 67.9% (50.0% to 82.1%) | 79.8% (66.7% to 91.7%) |
| Correct repair | 70.2% (58.3% to 82.1%) | 64.3% (50.0% to 78.6%) | 76.2% (65.5% to 85.7%) |
| Diagnosis right, with extras | 4.8% (1.2% to 9.5%) | 0.0% (0.0% to 0.0%) | 4.8% (0.0% to 11.9%) |
| Repair right, with extras | 1.2% (0.0% to 3.6%) | 0.0% (0.0% to 0.0%) | 7.1% (1.2% to 14.3%) |
| Firm diagnosis | 15.5% (6.0% to 25.0%) | 46.4% (28.6% to 60.7%) | 51.2% (35.7% to 65.5%) |
| Rightly no firm answer, of cases without proof | 83.3% (66.7% to 100.0%) | 100.0% (100.0% to 100.0%) | 100.0% (100.0% to 100.0%) |
| A correct Verified finding, of provable cases | not applicable | 54.2% (33.3% to 70.8%) | 59.7% (41.7% to 76.4%) |
| First idea right | not applicable | not applicable | 41.7% (29.8% to 53.6%) |
| The search was used | not applicable | not applicable | 10.7% (3.6% to 17.9%) |
| Ideas suggested | not applicable | not applicable | 2.30 (1.92 to 2.70) |
| Requests | 23.18 (18.86 to 28.93) | 126.29 (96.61 to 160.29) | 131.35 (89.43 to 178.20) |
| AI calls | 1.00 (1.00 to 1.00) | 0.00 (0.00 to 0.00) | 9.61 (8.73 to 10.60) |
| AI cost in dollars | 0.00086 (0.00080 to 0.00093) | 0.00 (0.00 to 0.00) | 0.00326 (0.00292 to 0.00367) |
| Seconds | 21.04 (12.13 to 32.41) | 51.10 (13.41 to 95.20) | 118.71 (44.32 to 206.07) |

## Correct diagnoses for each kind of fault

There are only a few cases of each kind, so these are examples and not firm results.

| Kind | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| One cause | 75.0% | 50.0% | 100.0% |
| Combined causes | 75.0% | 50.0% | 91.7% |
| Independent causes | 100.0% | 75.0% | 75.0% |
| One setting hiding another | 100.0% | 50.0% | 91.7% |
| Intermittent failure | 91.7% | 100.0% | 75.0% |
| Misleading obvious cause | 58.3% | 75.0% | 75.0% |
| Cannot be proven | 50.0% | 75.0% | 50.0% |

## Verified findings

Every cause labelled Verified counts, not only the final one. A single AI prompt runs no tests, so it has none.

| Version | Verified | False | False share | Cases with a false one | Wrong “could not be removed” |
| --- | --- | --- | --- | --- | --- |
| 2. Search without AI | 42 | 0 | 0.0% | 0 | 0 |
| 3. whodiffit | 50 | 0 | 0.0% | 0 | 0 |

No false result was seen. This does not mean that they are impossible.

In the runs of version 3, the agent named a correct Verified cause 43 times, and the search found one 0 times. In 41 runs there was none.

## The runs

- Version 2 stopped early at case-001, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-020, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-021, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-021, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-026, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-026, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-028, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-028, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-032, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-034, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-035, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-035, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-037, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-037, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-040, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-047, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-047, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-056, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-056, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-001, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-001, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-020, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-020, repeat 2: There are not enough requests left to undo this change.
- Version 2 stopped early at case-021, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-021, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-026, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-026, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-028, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-028, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-032, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-034, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-035, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-035, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-037, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-037, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-040, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-047, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-047, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-056, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-056, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-001, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-001, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-020, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-021, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-021, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-026, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-026, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-028, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-028, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-032, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-034, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-035, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-035, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-037, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-037, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-040, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-047, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-047, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-056, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-056, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- The scoring program failed at version 3 of case-034, repeat 1, so this run is in no average. Its full time is in the total above, and its highest cost too, unless its real cost was confirmed by hand. The reason: RuntimeError: The practice API did not start with practice_api/cases/scoring/case-034/fault.toml.
- Tokens of version 1: 336 input, 93,581 output, 205,419 stored_5_minutes.
- Tokens of version 3: 1,798 input, 250,769 output, 4,503,082 reused, 825,126 stored_5_minutes.

## What these cases can show

- The set is designed to show fairly large differences between versions. Smaller ones may not be visible.
- How well it shows a difference of 25 points depends on how often two versions disagree on the same case. In a simple yes-or-no calculation, the chance of finding it is about 71% if they disagree on half of the cases, and about 53% if they disagree on three quarters.
- If no false Verified result appears in 56 cases, the true rate for cases like these could still be about 5%. With 15 cases it could be 18%.
- The cases are made up and chosen by us. They are not a random sample of real failures, so these numbers say nothing about the error rate on real APIs.

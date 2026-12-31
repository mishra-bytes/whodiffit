# Result of the scoring cases

2026-12-31. AI model: claude-haiku-5-5. 56 cases, 3 repeats with each version. All runs together cost $0.73 and took at most 818 minutes.

## Comparison

The share of correct diagnoses is the main comparison. Each range holds the middle 95% of 10,000 draws of the cases within their kinds (seed 20260707). A range that includes zero shows no clear difference.

| Difference | Version 3 minus version 1 | Version 3 minus version 2 |
| --- | --- | --- |
| Correct diagnosis | 6.0% (-4.2% to 15.5%) | 16.1% (3.6% to 28.6%) |
| Correct repair | 8.3% (-1.2% to 17.3%) | 14.3% (1.8% to 26.8%) |
| Diagnosis right, with extras | 0.0% (-4.2% to 4.8%) | 3.0% (-0.6% to 7.7%) |
| Repair right, with extras | 7.1% (1.8% to 13.1%) | 7.7% (1.2% to 14.9%) |
| Firm diagnosis | 41.1% (28.6% to 53.0%) | 7.7% (-0.6% to 16.7%) |
| Rightly no firm answer, of cases without proof | 8.3% (0.0% to 20.8%) | 0.0% (0.0% to 0.0%) |
| A correct Verified finding, of provable cases | not applicable | 9.0% (-0.7% to 19.4%) |
| First idea right | not applicable | not applicable |
| The search was used | not applicable | not applicable |
| Ideas suggested | not applicable | not applicable |
| Requests | 141.33 (105.73 to 178.96) | 25.98 (-6.43 to 59.89) |
| AI calls | 9.02 (8.29 to 9.80) | 10.02 (9.29 to 10.80) |
| AI cost in dollars | 0.00259 (0.00229 to 0.00291) | 0.00347 (0.00316 to 0.00380) |
| Seconds | 130.47 (76.78 to 188.77) | 83.73 (46.97 to 125.65) |

## Averages

The runs of each case are averaged first, and then the cases.

| Measure | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Correct diagnosis | 74.4% (66.1% to 82.1%) | 64.3% (51.8% to 76.8%) | 80.4% (71.4% to 88.7%) |
| Correct repair | 68.5% (60.1% to 77.4%) | 62.5% (50.0% to 75.0%) | 76.8% (69.0% to 83.9%) |
| Diagnosis right, with extras | 4.8% (1.8% to 7.7%) | 1.8% (0.0% to 5.4%) | 4.8% (1.2% to 9.5%) |
| Repair right, with extras | 2.4% (0.0% to 5.4%) | 1.8% (0.0% to 5.4%) | 9.5% (4.2% to 15.5%) |
| Firm diagnosis | 14.9% (8.3% to 22.0%) | 48.2% (35.7% to 60.7%) | 56.0% (44.6% to 66.7%) |
| Rightly no firm answer, of cases without proof | 91.7% (79.2% to 100.0%) | 100.0% (100.0% to 100.0%) | 100.0% (100.0% to 100.0%) |
| A correct Verified finding, of provable cases | not applicable | 56.2% (41.7% to 70.8%) | 65.3% (52.1% to 77.8%) |
| First idea right | not applicable | not applicable | 44.0% (34.5% to 53.6%) |
| The search was used | not applicable | not applicable | 12.5% (8.3% to 16.7%) |
| Ideas suggested | not applicable | not applicable | 2.49 (2.17 to 2.83) |
| Requests | 28.18 (23.86 to 32.52) | 143.54 (120.38 to 168.36) | 169.51 (131.35 to 210.52) |
| AI calls | 1.00 (1.00 to 1.00) | 0.00 (0.00 to 0.00) | 10.02 (9.29 to 10.80) |
| AI cost in dollars | 0.00088 (0.00083 to 0.00092) | 0.00 (0.00 to 0.00) | 0.00347 (0.00316 to 0.00380) |
| Seconds | 31.11 (22.32 to 40.25) | 77.85 (46.44 to 112.87) | 161.58 (100.37 to 228.05) |

## Correct diagnoses for each kind of fault

There are only a few cases of each kind, so these are examples and not firm results.

| Kind | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| One cause | 83.3% | 62.5% | 100.0% |
| Combined causes | 41.7% | 50.0% | 83.3% |
| Independent causes | 100.0% | 75.0% | 79.2% |
| One setting hiding another | 79.2% | 62.5% | 91.7% |
| Intermittent failure | 87.5% | 62.5% | 70.8% |
| Misleading obvious cause | 70.8% | 62.5% | 79.2% |
| Cannot be proven | 58.3% | 75.0% | 58.3% |

## Verified findings

Every cause labelled Verified counts, not only the final one. A single AI prompt runs no tests, so it has none.

| Version | Verified | False | False share | Cases with a false one | Wrong “could not be removed” |
| --- | --- | --- | --- | --- | --- |
| 2. Search without AI | 84 | 0 | 0.0% | 0 | 0 |
| 3. whodiffit | 118 | 0 | 0.0% | 0 | 0 |

No false result was seen. This does not mean that they are impossible.

In the runs of version 3, the agent named a correct Verified cause 94 times, and the search found one 0 times. In 74 runs there was none.

## The runs

- Version 2 stopped early at case-001, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-002, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-002, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-003, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-006, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-006, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-015, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-020, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-021, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-021, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-023, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-023, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-026, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-026, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-028, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-028, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-029, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-029, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-032, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-034, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-035, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-035, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-037, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-037, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-038, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 1: There are not enough requests left to undo this change.
- Version 2 stopped early at case-040, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-047, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-047, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-048, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-048, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-050, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 1: There are not enough requests left to undo this change.
- Version 2 stopped early at case-053, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-053, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-056, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-056, repeat 1: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-001, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-001, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-002, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-002, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-003, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-004, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-006, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-006, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-020, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-020, repeat 2: There are not enough requests left to undo this change.
- Version 2 stopped early at case-021, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-021, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-023, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-023, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-026, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-026, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-028, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-028, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-029, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-029, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-032, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-034, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-035, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-035, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-036, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-037, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-037, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-038, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-040, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-047, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-047, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-048, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-048, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-050, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 2: There are not enough requests left to undo this change.
- Version 3 stopped early at case-052, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-053, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-053, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-056, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-056, repeat 2: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-001, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-001, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-002, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-002, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-003, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-006, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-006, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-020, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-021, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-021, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-023, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-026, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-026, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-028, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-028, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-029, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-029, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-032, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-034, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-035, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-035, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-037, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-037, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-038, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-040, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-047, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-047, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-048, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-048, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-050, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-052, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-053, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-053, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 2 stopped early at case-056, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- Version 3 stopped early at case-056, repeat 3: A change is not confirmed as undone, so its target is blocked and the case stopped. Run `whodiffit restore 1` to see what to put back.
- The scoring program failed at version 3 of case-034, repeat 1, so this run is in no average. Its full time is in the total above, and its highest cost too, unless its real cost was confirmed by hand. The reason: RuntimeError: The practice API did not start with practice_api/cases/scoring/case-034/fault.toml.
- Tokens of version 1: 672 input, 184,534 output, 440,751 stored_5_minutes.
- Tokens of version 3: 3,732 input, 517,759 output, 10,084,467 reused, 1,774,756 stored_5_minutes.

## What these cases can show

- The set is designed to show fairly large differences between versions. Smaller ones may not be visible.
- How well it shows a difference of 25 points depends on how often two versions disagree on the same case. In a simple yes-or-no calculation, the chance of finding it is about 71% if they disagree on half of the cases, and about 53% if they disagree on three quarters.
- If no false Verified result appears in 56 cases, the true rate for cases like these could still be about 5%. With 15 cases it could be 18%.
- The cases are made up and chosen by us. They are not a random sample of real failures, so these numbers say nothing about the error rate on real APIs.

# Every version and every case

All cases are made up, and the API is the practice API on this computer. These numbers are no validation with real failures of real APIs.

## Diagnosis

Whether the diagnosis is right, proven or not. If the cause is hidden at the provider, only naming none is right. Unavailable means that the run gave no answer. An AI prompt that wrongly says that no difference is the cause is wrong. Not firm means that the answer was not called certain.

| Runs | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Correct | 125 of 168 | 108 of 168 | 135 of 168 |
| Wrong | 43 of 168 | 3 of 168 | 28 of 168 |
| Unavailable | 0 of 168 | 57 of 168 | 5 of 168 |
| Not firm | 143 of 168 | 87 of 168 | 74 of 168 |
| Rightly not firm, of cases without proof | 22 of 24 | 24 of 24 | 24 of 24 |

## Verification

What the tests proved, apart from the diagnosis above. One AI prompt runs no tests.

| Findings | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Causes labelled Verified | not applicable | 84 | 118 |
| Falsely Verified | not applicable | 0 of 84 | 0 of 118 |
| Runs with a correct one, of provable cases | not applicable | 81 of 144 | 94 of 144 |

## What it took

A starting check sends the unchanged request. Every other request belongs to an experiment: the test itself, changing a setting, checking it and undoing it.

| In all runs | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Finished runs | 168 | 168 | 168 |
| Runs still missing | 0 | 0 | 0 |
| Attempts that failed | 0 | 0 | 1 |
| Stopped early | 0 | 66 | 58 |
| AI calls | 168 | 0 | 1684 |
| Refused by the provider | 0 | 0 | 0 |
| Tokens: input | 672 | 0 | 3,732 |
| Tokens: stored_5_minutes | 440,751 | 0 | 1,774,756 |
| Tokens: stored_1_hour | 0 | 0 | 0 |
| Tokens: reused | 0 | 0 | 10,084,467 |
| Tokens: output | 184,534 | 0 | 517,759 |
| Requests in starting checks | 4734 | 4734 | 4734 |
| Requests in experiments | 0 | 19380 | 23744 |
| Agent asked to look something up | 0 | 0 | 644 |
| Agent asked for a test | 0 | 0 | 619 |
| Cost | $0.147521 | $0.000000 | $0.582785 |
| Minutes | 87.1 | 218.0 | 452.4 |

## Requests for the same result

Only cases in which the search without AI and whodiffit both proved a right cause, and only the runs that did. A run that proves nothing can be short, so it is no saving. The runs of a case are averaged first.

| Case | Requests of the search | Requests of whodiffit |
| --- | --- | --- |
| case-005 | 249.0 | 210.7 |
| case-009 | 70.0 | 64.7 |
| case-010 | 58.0 | 70.0 |
| case-011 | 58.0 | 52.0 |
| case-012 | 122.0 | 116.0 |
| case-014 | 116.0 | 88.0 |
| case-016 | 247.0 | 238.7 |
| case-017 | 98.0 | 94.0 |
| case-018 | 58.0 | 70.0 |
| case-022 | 334.0 | 371.0 |
| case-025 | 70.0 | 62.0 |
| case-027 | 184.0 | 118.0 |
| case-030 | 76.0 | 68.0 |
| case-031 | 428.0 | 164.7 |
| case-033 | 169.0 | 118.0 |
| case-036 | 210.0 | 559.3 |
| case-039 | 138.0 | 160.0 |
| case-041 | 68.0 | 76.0 |
| case-042 | 208.0 | 350.0 |
| case-043 | 353.0 | 202.0 |
| case-044 | 232.0 | 182.0 |
| case-045 | 279.0 | 148.0 |
| case-049 | 76.0 | 60.0 |
| case-052 | 68.0 | 52.0 |
| case-054 | 236.0 | 340.0 |
| case-055 | 88.0 | 112.7 |

In these 26 cases together, whodiffit sent 3.4% fewer requests (95% range: -21.5% to 22.7%). Below zero means more requests.

## Every case

Each line holds all finished runs of one case with one version.

| Case | Kind | Version | Runs | Correct | Wrong | Unavailable | Not firm | Verified | Falsely Verified | Refused | Stopped early | AI calls | Tokens in | Tokens out | Check requests | Experiment requests | Cost | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| case-001 | Misleading obvious cause | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,840 | 4,738 | 48 | 0 | $0.003600 | 28 |
| case-001 | Misleading obvious cause | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 249 | $0.000000 | 8 |
| case-001 | Misleading obvious cause | 3 | 3 | 0 | 2 | 1 | 3 | 0 | 0 | 0 | 2 | 35 | 248,786 | 10,497 | 48 | 176 | $0.011481 | 87 |
| case-002 | One setting hiding another | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,098 | 3,831 | 48 | 0 | $0.002804 | 24 |
| case-002 | One setting hiding another | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 87 | $0.000000 | 4 |
| case-002 | One setting hiding another | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 20 | 96,748 | 5,157 | 48 | 15 | $0.005691 | 40 |
| case-003 | Misleading obvious cause | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 11,712 | 2,517 | 168 | 0 | $0.002723 | 260 |
| case-003 | Misleading obvious cause | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 270 | $0.000000 | 491 |
| case-003 | Misleading obvious cause | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 22 | 140,635 | 6,185 | 168 | 498 | $0.007720 | 959 |
| case-004 | Intermittent failure | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,726 | 4,204 | 171 | 0 | $0.003319 | 238 |
| case-004 | Intermittent failure | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 171 | 345 | $0.000000 | 373 |
| case-004 | Intermittent failure | 3 | 3 | 2 | 1 | 0 | 0 | 4 | 0 | 0 | 1 | 38 | 330,888 | 11,018 | 171 | 1469 | $0.014598 | 2122 |
| case-005 | Misleading obvious cause | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,711 | 3,066 | 48 | 0 | $0.002749 | 19 |
| case-005 | Misleading obvious cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 699 | $0.000000 | 17 |
| case-005 | Misleading obvious cause | 3 | 3 | 3 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 34 | 251,505 | 10,617 | 48 | 584 | $0.011898 | 88 |
| case-006 | Intermittent failure | 1 | 3 | 3 | 0 | 0 | 2 | not applicable | not applicable | 0 | 0 | 3 | 9,804 | 3,239 | 168 | 0 | $0.002846 | 263 |
| case-006 | Intermittent failure | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 156 | $0.000000 | 428 |
| case-006 | Intermittent failure | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 21 | 122,293 | 6,177 | 168 | 33 | $0.006972 | 379 |
| case-007 | Cannot be proven | 1 | 3 | 3 | 0 | 0 | 2 | not applicable | not applicable | 0 | 0 | 3 | 6,606 | 2,117 | 48 | 0 | $0.001885 | 15 |
| case-007 | Cannot be proven | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 186 | $0.000000 | 6 |
| case-007 | Cannot be proven | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 24 | 130,811 | 9,351 | 48 | 54 | $0.008745 | 63 |
| case-008 | Cannot be proven | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 5,433 | 1,835 | 48 | 0 | $0.001598 | 14 |
| case-008 | Cannot be proven | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 78 | $0.000000 | 4 |
| case-008 | Cannot be proven | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 31 | 186,012 | 8,963 | 48 | 126 | $0.009446 | 68 |
| case-009 | One setting hiding another | 1 | 3 | 3 | 0 | 0 | 2 | not applicable | not applicable | 0 | 0 | 3 | 9,030 | 4,111 | 48 | 0 | $0.003186 | 23 |
| case-009 | One setting hiding another | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 162 | $0.000000 | 6 |
| case-009 | One setting hiding another | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 22 | 130,665 | 7,218 | 48 | 146 | $0.007886 | 55 |
| case-010 | One cause | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 5,310 | 3,053 | 48 | 0 | $0.002192 | 18 |
| case-010 | One cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 126 | $0.000000 | 5 |
| case-010 | One cause | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 25 | 133,985 | 6,562 | 48 | 162 | $0.007463 | 51 |
| case-011 | One cause | 1 | 3 | 3 | 0 | 0 | 0 | not applicable | not applicable | 0 | 0 | 3 | 5,817 | 1,501 | 48 | 0 | $0.001479 | 12 |
| case-011 | One cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 126 | $0.000000 | 5 |
| case-011 | One cause | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 19 | 91,929 | 5,111 | 48 | 108 | $0.005873 | 42 |
| case-012 | Combined causes | 1 | 3 | 0 | 3 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 6,738 | 4,390 | 48 | 0 | $0.003039 | 27 |
| case-012 | Combined causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 318 | $0.000000 | 9 |
| case-012 | Combined causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 37 | 256,237 | 9,641 | 48 | 300 | $0.011299 | 82 |
| case-013 | Cannot be proven | 1 | 3 | 0 | 3 | 0 | 2 | not applicable | not applicable | 0 | 0 | 3 | 4,776 | 1,916 | 48 | 0 | $0.001556 | 14 |
| case-013 | Cannot be proven | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 84 | $0.000000 | 4 |
| case-013 | Cannot be proven | 3 | 3 | 0 | 3 | 0 | 3 | 0 | 0 | 0 | 0 | 35 | 226,900 | 11,848 | 48 | 180 | $0.011839 | 95 |
| case-014 | Combined causes | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 6,825 | 2,884 | 48 | 0 | $0.002296 | 19 |
| case-014 | Combined causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 300 | $0.000000 | 9 |
| case-014 | Combined causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 25 | 138,142 | 6,417 | 48 | 216 | $0.007453 | 56 |
| case-015 | Cannot be proven | 1 | 3 | 0 | 3 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,795 | 2,472 | 48 | 0 | $0.002463 | 17 |
| case-015 | Cannot be proven | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 1068 | $0.000000 | 26 |
| case-015 | Cannot be proven | 3 | 3 | 2 | 1 | 0 | 3 | 0 | 0 | 0 | 1 | 55 | 566,369 | 18,936 | 48 | 987 | $0.021201 | 154 |
| case-016 | Combined causes | 1 | 3 | 0 | 3 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 10,470 | 3,619 | 48 | 0 | $0.003120 | 21 |
| case-016 | Combined causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 693 | $0.000000 | 17 |
| case-016 | Combined causes | 3 | 3 | 3 | 0 | 0 | 0 | 7 | 0 | 0 | 0 | 36 | 286,520 | 12,101 | 48 | 668 | $0.013345 | 98 |
| case-017 | Independent causes | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 5,739 | 2,361 | 48 | 0 | $0.001900 | 16 |
| case-017 | Independent causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 246 | $0.000000 | 7 |
| case-017 | Independent causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 26 | 150,792 | 7,263 | 48 | 234 | $0.008055 | 62 |
| case-018 | One cause | 1 | 3 | 3 | 0 | 0 | 1 | not applicable | not applicable | 0 | 0 | 3 | 5,676 | 2,668 | 48 | 0 | $0.002044 | 17 |
| case-018 | One cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 126 | $0.000000 | 5 |
| case-018 | One cause | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 25 | 140,119 | 6,356 | 48 | 162 | $0.007568 | 50 |
| case-019 | Cannot be proven | 1 | 3 | 0 | 3 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,101 | 3,236 | 48 | 0 | $0.002507 | 20 |
| case-019 | Cannot be proven | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 417 | $0.000000 | 11 |
| case-019 | Cannot be proven | 3 | 3 | 0 | 3 | 0 | 3 | 0 | 0 | 0 | 0 | 38 | 285,476 | 15,052 | 48 | 277 | $0.014588 | 105 |
| case-020 | Intermittent failure | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,791 | 6,636 | 171 | 0 | $0.004294 | 250 |
| case-020 | Intermittent failure | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 171 | 348 | $0.000000 | 823 |
| case-020 | Intermittent failure | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 1 | 31 | 229,412 | 9,525 | 171 | 1200 | $0.012162 | 2033 |
| case-021 | Combined causes | 1 | 3 | 1 | 2 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 6,942 | 3,907 | 48 | 0 | $0.002823 | 24 |
| case-021 | Combined causes | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 183 | $0.000000 | 7 |
| case-021 | Combined causes | 3 | 3 | 2 | 1 | 0 | 3 | 0 | 0 | 0 | 3 | 31 | 195,129 | 9,017 | 48 | 115 | $0.009586 | 71 |
| case-022 | Misleading obvious cause | 1 | 3 | 1 | 2 | 0 | 2 | not applicable | not applicable | 0 | 0 | 3 | 6,903 | 2,816 | 168 | 0 | $0.002273 | 264 |
| case-022 | Misleading obvious cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 168 | 834 | $0.000000 | 1526 |
| case-022 | Misleading obvious cause | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 27 | 162,001 | 8,069 | 168 | 945 | $0.011711 | 1671 |
| case-023 | Cannot be proven | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,357 | 5,122 | 168 | 0 | $0.003732 | 273 |
| case-023 | Cannot be proven | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 426 | $0.000000 | 495 |
| case-023 | Cannot be proven | 3 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 2 | 34 | 257,112 | 12,192 | 168 | 516 | $0.012791 | 947 |
| case-024 | Cannot be proven | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 6,462 | 1,792 | 48 | 0 | $0.001705 | 13 |
| case-024 | Cannot be proven | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 69 | $0.000000 | 4 |
| case-024 | Cannot be proven | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 36 | 239,654 | 9,161 | 48 | 264 | $0.010594 | 77 |
| case-025 | Intermittent failure | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 6,555 | 2,065 | 48 | 0 | $0.001854 | 14 |
| case-025 | Intermittent failure | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 162 | $0.000000 | 6 |
| case-025 | Intermittent failure | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 15 | 67,321 | 4,384 | 48 | 138 | $0.005031 | 39 |
| case-026 | Independent causes | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,209 | 2,936 | 48 | 0 | $0.002371 | 18 |
| case-026 | Independent causes | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 57 | $0.000000 | 3 |
| case-026 | Independent causes | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 31 | 181,443 | 7,932 | 48 | 61 | $0.008609 | 65 |
| case-027 | Independent causes | 1 | 3 | 3 | 0 | 0 | 1 | not applicable | not applicable | 0 | 0 | 3 | 6,801 | 2,018 | 48 | 0 | $0.001860 | 14 |
| case-027 | Independent causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 504 | $0.000000 | 13 |
| case-027 | Independent causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 31 | 194,330 | 8,479 | 48 | 306 | $0.009610 | 73 |
| case-028 | One setting hiding another | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,113 | 4,331 | 48 | 0 | $0.003056 | 24 |
| case-028 | One setting hiding another | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 147 | $0.000000 | 6 |
| case-028 | One setting hiding another | 3 | 3 | 2 | 1 | 0 | 3 | 0 | 0 | 0 | 3 | 25 | 145,915 | 7,889 | 48 | 69 | $0.008210 | 61 |
| case-029 | Misleading obvious cause | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 6,960 | 3,479 | 48 | 0 | $0.002610 | 22 |
| case-029 | Misleading obvious cause | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 87 | $0.000000 | 4 |
| case-029 | Misleading obvious cause | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 24 | 133,242 | 7,140 | 48 | 51 | $0.007499 | 55 |
| case-030 | Intermittent failure | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 5,970 | 1,997 | 48 | 0 | $0.001746 | 15 |
| case-030 | Intermittent failure | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 180 | $0.000000 | 6 |
| case-030 | Intermittent failure | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 21 | 107,519 | 5,569 | 48 | 156 | $0.006461 | 46 |
| case-031 | Combined causes | 1 | 3 | 3 | 0 | 0 | 2 | not applicable | not applicable | 0 | 0 | 3 | 9,123 | 4,369 | 48 | 0 | $0.003326 | 26 |
| case-031 | Combined causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 1236 | $0.000000 | 31 |
| case-031 | Combined causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 22 | 133,249 | 7,553 | 48 | 446 | $0.008284 | 61 |
| case-032 | Intermittent failure | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,574 | 4,199 | 48 | 0 | $0.003172 | 26 |
| case-032 | Intermittent failure | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 462 | $0.000000 | 12 |
| case-032 | Intermittent failure | 3 | 3 | 0 | 3 | 0 | 3 | 0 | 0 | 0 | 3 | 20 | 103,242 | 5,387 | 48 | 21 | $0.006059 | 44 |
| case-033 | Independent causes | 1 | 3 | 3 | 0 | 0 | 1 | not applicable | not applicable | 0 | 0 | 3 | 5,946 | 1,917 | 48 | 0 | $0.001703 | 13 |
| case-033 | Independent causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 459 | $0.000000 | 12 |
| case-033 | Independent causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 33 | 201,384 | 10,166 | 48 | 306 | $0.010595 | 80 |
| case-034 | Independent causes | 1 | 3 | 3 | 0 | 0 | 0 | not applicable | not applicable | 0 | 0 | 3 | 9,552 | 1,681 | 168 | 0 | $0.002035 | 255 |
| case-034 | Independent causes | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 348 | $0.000000 | 913 |
| case-034 | Independent causes | 3 | 3 | 0 | 3 | 0 | 2 | 1 | 0 | 0 | 3 | 60 | 550,811 | 22,284 | 168 | 1280 | $0.022539 | 2745 |
| case-035 | One cause | 1 | 3 | 1 | 2 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 5,505 | 3,031 | 48 | 0 | $0.002205 | 20 |
| case-035 | One cause | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 27 | $0.000000 | 3 |
| case-035 | One cause | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 18 | 82,055 | 5,182 | 48 | 15 | $0.005436 | 39 |
| case-036 | One setting hiding another | 1 | 3 | 1 | 2 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,028 | 4,707 | 168 | 0 | $0.003357 | 269 |
| case-036 | One setting hiding another | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 168 | 462 | $0.000000 | 975 |
| case-036 | One setting hiding another | 3 | 3 | 2 | 1 | 0 | 0 | 5 | 0 | 0 | 1 | 42 | 369,892 | 14,509 | 168 | 1510 | $0.019144 | 2288 |
| case-037 | One cause | 1 | 3 | 3 | 0 | 0 | 0 | not applicable | not applicable | 0 | 0 | 3 | 5,538 | 1,805 | 168 | 0 | $0.001596 | 257 |
| case-037 | One cause | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 75 | $0.000000 | 397 |
| case-037 | One cause | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 21 | 98,939 | 5,514 | 168 | 33 | $0.005859 | 379 |
| case-038 | Independent causes | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 10,746 | 4,474 | 168 | 0 | $0.003582 | 270 |
| case-038 | Independent causes | 2 | 3 | 0 | 3 | 0 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 726 | $0.000000 | 1666 |
| case-038 | Independent causes | 3 | 3 | 1 | 2 | 0 | 1 | 2 | 0 | 0 | 3 | 44 | 421,645 | 13,369 | 168 | 1305 | $0.015954 | 2579 |
| case-039 | Misleading obvious cause | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,217 | 5,270 | 48 | 0 | $0.003663 | 31 |
| case-039 | Misleading obvious cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 366 | $0.000000 | 10 |
| case-039 | Misleading obvious cause | 3 | 3 | 3 | 0 | 0 | 0 | 4 | 0 | 0 | 0 | 39 | 307,782 | 13,148 | 48 | 432 | $0.014148 | 108 |
| case-040 | Combined causes | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,819 | 3,470 | 168 | 0 | $0.002964 | 263 |
| case-040 | Combined causes | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 345 | $0.000000 | 434 |
| case-040 | Combined causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 37 | 291,719 | 10,828 | 168 | 1044 | $0.012722 | 1607 |
| case-041 | One cause | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 6,600 | 2,738 | 48 | 0 | $0.002195 | 17 |
| case-041 | One cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 156 | $0.000000 | 6 |
| case-041 | One cause | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 21 | 111,678 | 5,845 | 48 | 180 | $0.006696 | 47 |
| case-042 | Misleading obvious cause | 1 | 3 | 2 | 1 | 0 | 0 | not applicable | not applicable | 0 | 0 | 3 | 8,796 | 3,570 | 168 | 0 | $0.002886 | 265 |
| case-042 | Misleading obvious cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 168 | 456 | $0.000000 | 975 |
| case-042 | Misleading obvious cause | 3 | 3 | 3 | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 20 | 115,474 | 7,152 | 168 | 882 | $0.009459 | 1575 |
| case-043 | One setting hiding another | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,286 | 3,803 | 48 | 0 | $0.002939 | 22 |
| case-043 | One setting hiding another | 2 | 3 | 3 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 1011 | $0.000000 | 25 |
| case-043 | One setting hiding another | 3 | 3 | 3 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 26 | 167,530 | 9,715 | 48 | 558 | $0.009970 | 75 |
| case-044 | One cause | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,604 | 2,532 | 168 | 0 | $0.002342 | 260 |
| case-044 | One cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 168 | 528 | $0.000000 | 1037 |
| case-044 | One cause | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 20 | 107,826 | 5,527 | 168 | 378 | $0.006553 | 835 |
| case-045 | One setting hiding another | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,619 | 3,755 | 48 | 0 | $0.002957 | 23 |
| case-045 | One setting hiding another | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 789 | $0.000000 | 20 |
| case-045 | One setting hiding another | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 32 | 223,007 | 10,314 | 48 | 396 | $0.011244 | 79 |
| case-046 | Cannot be proven | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 5,517 | 3,000 | 48 | 0 | $0.002191 | 20 |
| case-046 | Cannot be proven | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 48 | $0.000000 | 3 |
| case-046 | Cannot be proven | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 51 | 439,421 | 15,809 | 48 | 306 | $0.017362 | 119 |
| case-047 | One setting hiding another | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,725 | 4,732 | 48 | 0 | $0.003333 | 29 |
| case-047 | One setting hiding another | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 27 | $0.000000 | 3 |
| case-047 | One setting hiding another | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 20 | 106,737 | 5,821 | 48 | 33 | $0.006382 | 46 |
| case-048 | One cause | 1 | 3 | 3 | 0 | 0 | 2 | not applicable | not applicable | 0 | 0 | 3 | 10,068 | 1,929 | 168 | 0 | $0.002224 | 256 |
| case-048 | One cause | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 135 | $0.000000 | 398 |
| case-048 | One cause | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 22 | 125,731 | 6,073 | 168 | 33 | $0.006920 | 381 |
| case-049 | Intermittent failure | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,587 | 3,877 | 48 | 0 | $0.002888 | 24 |
| case-049 | Intermittent failure | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 180 | $0.000000 | 6 |
| case-049 | Intermittent failure | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 20 | 105,648 | 5,242 | 48 | 132 | $0.006372 | 47 |
| case-050 | Combined causes | 1 | 3 | 1 | 2 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 7,458 | 3,707 | 168 | 0 | $0.002787 | 265 |
| case-050 | Combined causes | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 798 | $0.000000 | 863 |
| case-050 | Combined causes | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 38 | 305,098 | 12,234 | 168 | 1326 | $0.014628 | 1685 |
| case-051 | Combined causes | 1 | 3 | 0 | 3 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,841 | 4,061 | 168 | 0 | $0.003137 | 268 |
| case-051 | Combined causes | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 360 | $0.000000 | 313 |
| case-051 | Combined causes | 3 | 3 | 0 | 2 | 1 | 3 | 0 | 0 | 0 | 3 | 60 | 650,504 | 18,239 | 168 | 1528 | $0.022119 | 1828 |
| case-052 | Misleading obvious cause | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,531 | 2,978 | 48 | 0 | $0.002682 | 20 |
| case-052 | Misleading obvious cause | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 156 | $0.000000 | 5 |
| case-052 | Misleading obvious cause | 3 | 3 | 1 | 2 | 0 | 2 | 1 | 0 | 0 | 2 | 19 | 101,486 | 5,391 | 48 | 46 | $0.006151 | 40 |
| case-053 | Intermittent failure | 1 | 3 | 2 | 1 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 9,135 | 3,486 | 168 | 0 | $0.002887 | 265 |
| case-053 | Intermittent failure | 2 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 168 | 411 | $0.000000 | 614 |
| case-053 | Intermittent failure | 3 | 3 | 0 | 3 | 0 | 3 | 0 | 0 | 0 | 3 | 20 | 113,222 | 5,848 | 168 | 33 | $0.006623 | 378 |
| case-054 | Independent causes | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 10,638 | 3,605 | 48 | 0 | $0.003134 | 21 |
| case-054 | Independent causes | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 660 | $0.000000 | 17 |
| case-054 | Independent causes | 3 | 3 | 3 | 0 | 0 | 0 | 11 | 0 | 0 | 0 | 45 | 393,015 | 15,399 | 48 | 972 | $0.016646 | 145 |
| case-055 | One setting hiding another | 1 | 3 | 0 | 3 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,898 | 3,598 | 48 | 0 | $0.002913 | 23 |
| case-055 | One setting hiding another | 2 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 48 | 216 | $0.000000 | 7 |
| case-055 | One setting hiding another | 3 | 3 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 37 | 285,370 | 11,421 | 48 | 290 | $0.012895 | 90 |
| case-056 | Independent causes | 1 | 3 | 3 | 0 | 0 | 3 | not applicable | not applicable | 0 | 0 | 3 | 8,802 | 3,383 | 48 | 0 | $0.002793 | 21 |
| case-056 | Independent causes | 2 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 48 | 210 | $0.000000 | 7 |
| case-056 | Independent causes | 3 | 3 | 3 | 0 | 0 | 3 | 0 | 0 | 0 | 3 | 23 | 122,600 | 5,962 | 48 | 43 | $0.006640 | 53 |

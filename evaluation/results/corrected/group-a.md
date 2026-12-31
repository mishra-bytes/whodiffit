**Only the 28 cases of author group A. The limits were for all 56 cases together.**

# Result of the scoring cases

2026-12-31. AI model: claude-haiku-5-5. 28 cases, 3 repeats with each version. All runs together cost $0.39 and took 559 minutes.

## Comparison

The share of correct diagnoses is the main comparison. Each range holds the middle 95% of 10,000 draws of the cases within their kinds (seed 20260707). A range that includes zero shows no clear difference.

| Difference | Version 3 minus version 1 | Version 3 minus version 2 |
| --- | --- | --- |
| Correct diagnosis | 16.7% (4.8% to 28.6%) | 8.3% (-1.2% to 19.0%) |
| Correct repair | 13.1% (1.2% to 23.8%) | 4.8% (-6.0% to 16.7%) |
| Diagnosis right, with extras | 0.0% (-3.6% to 4.8%) | 1.2% (-2.4% to 4.8%) |
| Repair right, with extras | 8.3% (-1.2% to 17.9%) | 8.3% (-3.6% to 20.2%) |
| Firm diagnosis | 66.7% (54.8% to 77.4%) | 13.1% (3.6% to 25.0%) |
| Rightly no firm answer, of cases without proof | 0.0% (0.0% to 0.0%) | 0.0% (0.0% to 0.0%) |
| A correct Verified finding, of provable cases | not applicable | 15.3% (4.2% to 29.2%) |
| First idea right | not applicable | not applicable |
| The search was used | not applicable | not applicable |
| Ideas suggested | not applicable | not applicable |
| Requests | 201.33 (151.36 to 253.12) | 52.58 (10.54 to 99.79) |
| AI calls | 9.68 (8.80 to 10.61) | 10.68 (9.80 to 11.61) |
| AI cost in dollars | 0.00290 (0.00249 to 0.00332) | 0.00379 (0.00337 to 0.00423) |
| Seconds | 189.91 (112.38 to 275.13) | 103.80 (52.15 to 162.69) |

## Averages

The runs of each case are averaged first, and then the cases.

| Measure | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Correct diagnosis | 70.2% (60.7% to 79.8%) | 78.6% (64.3% to 92.9%) | 86.9% (76.2% to 95.2%) |
| Correct repair | 66.7% (56.0% to 76.2%) | 75.0% (60.7% to 89.3%) | 79.8% (70.2% to 88.1%) |
| Diagnosis right, with extras | 4.8% (1.2% to 8.3%) | 3.6% (0.0% to 10.7%) | 4.8% (0.0% to 10.7%) |
| Repair right, with extras | 3.6% (0.0% to 7.1%) | 3.6% (0.0% to 10.7%) | 11.9% (3.6% to 21.4%) |
| Firm diagnosis | 14.3% (4.8% to 25.0%) | 67.9% (53.6% to 78.6%) | 81.0% (73.8% to 85.7%) |
| Rightly no firm answer, of cases without proof | 100.0% (100.0% to 100.0%) | 100.0% (100.0% to 100.0%) | 100.0% (100.0% to 100.0%) |
| A correct Verified finding, of provable cases | not applicable | 79.2% (62.5% to 91.7%) | 94.4% (86.1% to 100.0%) |
| First idea right | not applicable | not applicable | 45.2% (34.5% to 58.3%) |
| The search was used | not applicable | not applicable | 14.3% (10.7% to 17.9%) |
| Ideas suggested | not applicable | not applicable | 2.77 (2.38 to 3.18) |
| Requests | 33.18 (26.04 to 40.32) | 181.93 (147.29 to 217.18) | 234.51 (179.33 to 291.32) |
| AI calls | 1.00 (1.00 to 1.00) | 0.00 (0.00 to 0.00) | 10.68 (9.80 to 11.61) |
| AI cost in dollars | 0.00089 (0.00084 to 0.00095) | 0.00 (0.00 to 0.00) | 0.00379 (0.00337 to 0.00423) |
| Seconds | 41.17 (26.82 to 55.79) | 127.27 (70.90 to 188.81) | 231.07 (141.31 to 328.86) |

## Correct diagnoses for each kind of fault

There are only a few cases of each kind, so these are examples and not firm results.

| Kind | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| One cause | 91.7% | 100.0% | 100.0% |
| Combined causes | 8.3% | 50.0% | 75.0% |
| Independent causes | 100.0% | 75.0% | 83.3% |
| One setting hiding another | 58.3% | 100.0% | 91.7% |
| Intermittent failure | 83.3% | 75.0% | 91.7% |
| Misleading obvious cause | 83.3% | 75.0% | 100.0% |
| Cannot be proven | 66.7% | 75.0% | 66.7% |

## Verified findings

Every cause labelled Verified counts, not only the final one. A single AI prompt runs no tests, so it has none.

| Version | Verified | False | False share | Cases with a false one | Wrong “could not be removed” |
| --- | --- | --- | --- | --- | --- |
| 2. Search without AI | 57 | 0 | 0.0% | 0 | 0 |
| 3. whodiffit | 86 | 0 | 0.0% | 0 | 0 |

No false result was seen. This does not mean that they are impossible.

In the runs of version 3, the agent named a correct Verified cause 68 times, and the search found one 0 times. In 16 runs there was none.

## The runs

- Version 2 stopped early at case-003, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-015, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-023, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-023, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-038, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 1: There are not enough requests left to undo this change.
- Version 2 stopped early at case-050, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 1: There are not enough requests left to undo this change.
- Version 2 stopped early at case-003, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-004, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-023, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-023, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-036, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-038, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-050, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 2: There are not enough requests left to undo this change.
- Version 2 stopped early at case-003, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-004, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-023, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-038, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-038, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-050, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-051, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-051, repeat 3: There are not enough requests left to prove what the search could find.
- Tokens of version 1: 336 input, 90,953 output, 235,332 stored_5_minutes.
- Tokens of version 3: 1,974 input, 270,737 output, 5,725,568 reused, 1,000,097 stored_5_minutes.

## What these cases can show

- The set is designed to show fairly large differences between versions. Smaller ones may not be visible.
- How well it shows a difference of 25 points depends on how often two versions disagree on the same case. In a simple yes-or-no calculation, the chance of finding it is about 71% if they disagree on half of the cases, and about 53% if they disagree on three quarters.
- If no false Verified result appears in 56 cases, the true rate for cases like these could still be about 5%. With 15 cases it could be 18%.
- The cases are made up and chosen by us. They are not a random sample of real failures, so these numbers say nothing about the error rate on real APIs.

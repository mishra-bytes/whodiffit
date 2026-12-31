**Only the 28 cases of author group B. The limits were for all 56 cases together.**

# Result of the scoring cases

2026-12-31. AI model: claude-haiku-5-5. 28 cases, 3 repeats with each version. All runs together cost $0.38 and took 288 minutes.

## Comparison

The share of correct diagnoses is the main comparison. Each range holds the middle 95% of 10,000 draws of the cases within their kinds (seed 20260707). A range that includes zero shows no clear difference.

| Difference | Version 3 minus version 1 | Version 3 minus version 2 |
| --- | --- | --- |
| Correct diagnosis | 8.3% (-1.2% to 16.7%) | 1.2% (-13.1% to 15.5%) |
| Correct repair | 14.3% (3.6% to 25.0%) | 13.1% (0.0% to 27.4%) |
| Diagnosis right, with extras | 0.0% (-7.1% to 8.3%) | 1.2% (-9.5% to 10.7%) |
| Repair right, with extras | 4.8% (-1.2% to 11.9%) | 2.4% (-6.0% to 10.7%) |
| Firm diagnosis | 64.3% (50.0% to 76.2%) | 15.5% (3.6% to 27.4%) |
| Rightly no firm answer, of cases without proof | 16.7% (0.0% to 33.3%) | 0.0% (0.0% to 0.0%) |
| A correct Verified finding, of provable cases | not applicable | 18.1% (4.2% to 31.9%) |
| First idea right | not applicable | not applicable |
| The search was used | not applicable | not applicable |
| Ideas suggested | not applicable | not applicable |
| Requests | 143.49 (111.04 to 179.56) | -4.05 (-48.20 to 40.43) |
| AI calls | 9.24 (8.26 to 10.30) | 10.24 (9.26 to 11.30) |
| AI cost in dollars | 0.00277 (0.00236 to 0.00323) | 0.00364 (0.00321 to 0.00411) |
| Seconds | 106.00 (39.66 to 183.58) | 69.53 (21.95 to 122.91) |

## Averages

The runs of each case are averaged first, and then the cases.

| Measure | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| Correct diagnosis | 78.6% (69.0% to 88.1%) | 85.7% (71.4% to 96.4%) | 86.9% (77.4% to 96.4%) |
| Correct repair | 70.2% (58.3% to 82.1%) | 71.4% (57.1% to 85.7%) | 84.5% (77.4% to 90.5%) |
| Diagnosis right, with extras | 4.8% (1.2% to 9.5%) | 3.6% (0.0% to 10.7%) | 4.8% (0.0% to 11.9%) |
| Repair right, with extras | 1.2% (0.0% to 3.6%) | 3.6% (0.0% to 10.7%) | 6.0% (1.2% to 11.9%) |
| Firm diagnosis | 15.5% (6.0% to 25.0%) | 64.3% (53.6% to 75.0%) | 79.8% (72.6% to 85.7%) |
| Rightly no firm answer, of cases without proof | 83.3% (66.7% to 100.0%) | 100.0% (100.0% to 100.0%) | 100.0% (100.0% to 100.0%) |
| A correct Verified finding, of provable cases | not applicable | 75.0% (62.5% to 87.5%) | 93.1% (84.7% to 100.0%) |
| First idea right | not applicable | not applicable | 44.0% (32.1% to 56.0%) |
| The search was used | not applicable | not applicable | 11.9% (4.8% to 19.0%) |
| Ideas suggested | not applicable | not applicable | 2.58 (2.17 to 3.04) |
| Requests | 23.18 (18.86 to 28.93) | 170.71 (135.21 to 209.93) | 166.67 (129.67 to 207.76) |
| AI calls | 1.00 (1.00 to 1.00) | 0.00 (0.00 to 0.00) | 10.24 (9.26 to 11.30) |
| AI cost in dollars | 0.00086 (0.00080 to 0.00093) | 0.00 (0.00 to 0.00) | 0.00364 (0.00321 to 0.00411) |
| Seconds | 21.04 (12.13 to 32.41) | 57.51 (19.02 to 103.75) | 127.04 (51.86 to 215.01) |

## Correct diagnoses for each kind of fault

There are only a few cases of each kind, so these are examples and not firm results.

| Kind | 1. One AI prompt | 2. Search without AI | 3. whodiffit |
| --- | --- | --- | --- |
| One cause | 75.0% | 100.0% | 100.0% |
| Combined causes | 75.0% | 75.0% | 100.0% |
| Independent causes | 100.0% | 75.0% | 75.0% |
| One setting hiding another | 100.0% | 100.0% | 91.7% |
| Intermittent failure | 91.7% | 100.0% | 100.0% |
| Misleading obvious cause | 58.3% | 75.0% | 91.7% |
| Cannot be proven | 50.0% | 75.0% | 50.0% |

## Verified findings

Every cause labelled Verified counts, not only the final one. A single AI prompt runs no tests, so it has none.

| Version | Verified | False | False share | Cases with a false one | Wrong “could not be removed” |
| --- | --- | --- | --- | --- | --- |
| 2. Search without AI | 57 | 0 | 0.0% | 0 | 0 |
| 3. whodiffit | 75 | 0 | 0.0% | 0 | 0 |

No false result was seen. This does not mean that they are impossible.

In the runs of version 3, the agent named a correct Verified cause 66 times, and the search found one 1 times. In 17 runs there was none.

## The runs

- Version 2 stopped early at case-020, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-034, repeat 1: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-040, repeat 1: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-020, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-020, repeat 2: There are not enough requests left to undo this change.
- Version 2 stopped early at case-034, repeat 2: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 2: The request limit of this case is reached.
- Version 2 stopped early at case-040, repeat 2: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-020, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-034, repeat 3: There are not enough requests left to prove what the search could find.
- Version 3 stopped early at case-034, repeat 3: There are not enough requests left to prove what the search could find.
- Version 2 stopped early at case-040, repeat 3: There are not enough requests left to prove what the search could find.
- Tokens of version 1: 336 input, 93,581 output, 205,419 stored_5_minutes.
- Tokens of version 3: 1,908 input, 281,703 output, 5,109,824 reused, 902,355 stored_5_minutes.

## What these cases can show

- The set is designed to show fairly large differences between versions. Smaller ones may not be visible.
- How well it shows a difference of 25 points depends on how often two versions disagree on the same case. In a simple yes-or-no calculation, the chance of finding it is about 71% if they disagree on half of the cases, and about 53% if they disagree on three quarters.
- If no false Verified result appears in 56 cases, the true rate for cases like these could still be about 5%. With 15 cases it could be 18%.
- The cases are made up and chosen by us. They are not a random sample of real failures, so these numbers say nothing about the error rate on real APIs.

# The final scoring

56 made-up cases, three ways to find the cause, three runs each: 504 runs. The short version is in the [main README](../../README.md#how-well-it-works). The rules are in [docs/TESTING.md](../../docs/TESTING.md), sections 5 and 7, and were fixed before the cases were written.

| | |
| --- | --- |
| Date | 30 and 31 December 2026 (UTC) |
| AI model | Claude Haiku 5.5 (`claude-haiku-5-5`), medium effort, the same for the AI prompt and the agent |
| Code that was measured | commit `7998551`, version 1.0.0 |
| Cost of the AI | $0.73 for the 504 runs and $0.14 for the 82 repeated ones |
| Time | 757 minutes and 156 minutes |

## Files

- [`corrected/`](corrected/report.md): the result that counts. The 82 repeated runs replace the first ones.
- [`original/`](original/report.md): the first result, with the mistake described below. It is kept unchanged.
- In both: `report.md` has the measures and every case, `verified.md` sorts what was labelled Verified, and `group-a.md` and `group-b.md` show the two halves of the cases.
- [`kinds.md`](kinds.md): the correct diagnoses for each kind of fault with their 95% ranges, which the reports leave out.
- `runs-original.jsonl.gz` and `runs-repeated.jsonl.gz`: every run with its score, all saved steps and all changes, one run on each line. The runs of the search and of the agent also have their report. One AI prompt has none, so its answer is in the saved steps. The first file also has the failed start of case-034, without a score. `gunzip -c runs-original.jsonl.gz` shows them. The single requests to the practice API are not included. In one error message, the path of a folder on the computer was left out.
- The cases are in [`practice_api/cases/scoring/`](../../practice_api/cases/scoring), and the right answers in [`evaluation/answers/scoring/`](../answers/scoring).

In the reports, version 1 is one AI prompt, version 2 the search without AI, and version 3 the AI agent ("whodiffit").

## The mistake in the scoring program

Some settings can only be changed by hand. In the scoring, a program plays that person. `whodiffit` hides the customer ID in its question. The program compared the question with the text that still had the ID, so it did not know the question and failed. The clean-up afterwards covered this error, so these runs were saved as finished, although they had been cut short.

This happened in 82 of the 504 runs, in 15 cases: 39 runs of the search and 43 of the agent. They were found by this error and not by their score. Two small corrections were made, only in the scoring program (`evaluation/approval.py` and `evaluation/one_run.py`). `whodiffit`, the agent's instructions, the model, the cases and the rules stayed the same.

Before the repeats started, it was fixed that all 82 are done again, also those with a correct diagnosis, and that the new run counts, also if it is worse.

| 82 repeated runs | Correct before | Correct after | From wrong to correct | From correct to wrong |
| --- | --- | --- | --- | --- |
| Search without AI | 3 of 39 | 33 of 39 | 33 | 3 |
| AI agent | 31 of 43 | 42 of 43 | 11 | 0 |

These runs were repeated:

| Case | Search without AI, repeat | AI agent, repeat |
| --- | --- | --- |
| case-001 | 1, 2, 3 | 2, 3 |
| case-002 | 1, 2, 3 | 1, 2, 3 |
| case-006 | 1, 2, 3 | 1, 2, 3 |
| case-021 | 1, 2, 3 | 1, 2, 3 |
| case-026 | 1, 2, 3 | 1, 2, 3 |
| case-028 | 1, 2, 3 | 1, 2, 3 |
| case-029 | 1, 2, 3 | 1, 2, 3 |
| case-032 | none | 1, 2, 3 |
| case-035 | 1, 2, 3 | 1, 2, 3 |
| case-037 | 1, 2, 3 | 1, 2, 3 |
| case-047 | 1, 2, 3 | 1, 2, 3 |
| case-048 | 1, 2, 3 | 1, 2, 3 |
| case-052 | none | 2, 3 |
| case-053 | 1, 2, 3 | 1, 2, 3 |
| case-056 | 1, 2, 3 | 1, 2, 3 |

One more run was done again: the first try of case-034, repeat 1, with the agent. The practice API did not start, so nothing was sent and nothing was paid. The line "Attempts that failed" in the corrected report does not count it.

## Why the search lost case-056

This case has three independent causes. Each one alone causes the failure, and only all three together repair it. By the rules, each one alone or all three together is a correct diagnosis.

- **First runs:** they were cut short right after the search had shown that the first cause breaks the working setup. So this single cause was its last answer, which is correct.
- **Repeated runs:** the search went on. It showed the same for the second cause, which must be changed by hand, and then for the first two together. Two of three is not a listed answer, so its last answer is wrong. It proved nothing in either run.

The search could not find all three. It tries a setting that must be changed by hand only alone, and together with sets that already worked in one direction ([docs/TEST_ENGINE.md](../../docs/TEST_ENGINE.md), section 7.2). This is a known limit, and the report of the run says that larger sets were not all tried. The agent proved all three together in each of its three runs.

## Checks of the result

- **The search did the same each time.** It uses no AI, so its three runs of a case should be the same. They are, in all 56 cases of both results: every test, every single pass or failure, every label and the answer.
- **All 504 runs of the corrected result** were checked before a score was opened. All 550 changes by hand were made and put back, no request used the credential of another customer, and no run ended with an error of the scoring program.
- **The scores were calculated a second time** from the raw records, with a separate program written only from the rules. Every run has the same score for diagnosis and repair, in both results.
- Runs that stopped because of a limit stay in the result.

## The cases

- They were written with the help of AI, after the code was fixed, in two groups of 28 (A and B). The writers had not seen the agent's instructions, the single prompt, the older cases or any result.
- Before the scoring, each half was checked by the other side. 16 cases were corrected and 9 replaced. After that, no case was changed or removed.
- They are made up and chosen for this project, so they say nothing certain about failures of real APIs.

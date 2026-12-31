# Results

## How well it works

**In short:** on 56 made-up cases, the AI agent gave the correct diagnosis clearly more often than one AI prompt. Its lead over the search without AI is **not clear**, and it is slower. It did prove a right cause clearly more often than the search.

Three ways to find the cause were compared, with the AI model Claude Haiku 5.5:

- **One AI prompt:** the model sees the differences, logs and documents once, and answers. It tests nothing.
- **Search without AI:** `--no-ai`. The test runner tries the differences in a fixed order.
- **AI agent:** whodiffit as described in the [README](../README.md).

Each case ran three times with each of them. A diagnosis is correct only if it is exactly one of the answers that were listed for the case before the runs, without extra settings. It can be correct without being proven. A case with several causes has several right answers. In a few cases the cause is hidden at the API provider, and then only "none of these differences" is right.

### The final scoring

The code, the agent's instructions, the model and the rules were fixed first (commit `7998551`, version 1.0.0). Only then were the 56 cases written, eight of each of seven kinds. It ran on 30 and 31 December 2026.

**Corrected result.** The brackets hold the 95% range.

| 56 cases, 168 runs each | One AI prompt | Search without AI | AI agent |
| --- | --- | --- | --- |
| **Correct diagnosis** | 125 runs, 74.4% (66.1 to 82.1) | 138 runs, 82.1% (73.2 to 91.1) | 146 runs, 86.9% (79.8 to 93.5) |
| Correct repair | 115 runs, 68.5% (60.1 to 77.4) | 123 runs, 73.2% (62.5 to 83.9) | 138 runs, 82.1% (75.6 to 87.5) |
| Runs of provable cases with a correct Verified finding | cannot verify | 77.1% (66.7 to 87.5) | 93.8% (87.5 to 98.6) |
| Requests to the tested API, average | 28 (24 to 33) | 176 (150 to 205) | 201 (165 to 238) |
| Time, average | 31 s (22 to 40) | 92 s (57 to 131) | 179 s (117 to 245) |
| Cost of the AI, average | $0.0009 (0.0008 to 0.0009) | none | $0.0037 (0.0034 to 0.0041) |
| Runs that stopped early | 0 | 27 | 15 |

| Lead of the agent, in points | Over one AI prompt | Over the search without AI |
| --- | --- | --- |
| **Correct diagnosis** | +12.5 (4.8 to 20.2) | +4.8 (−3.6 to 13.1), **not clear** |
| Correct repair | +13.7 (4.8 to 22.6) | +8.9 (0.0 to 18.5), not clear |
| Runs of provable cases with a correct Verified finding | cannot be compared | +16.7 (6.9 to 27.1) |

A range that includes zero shows no clear difference. The three runs of a case are averaged first, because repeats of one case are not new evidence. For each range, the cases were drawn again at random 10,000 times.

**Original result, with a mistake in the scoring program.** In 82 of the 504 runs, the program that plays the person who changes a setting by hand did not know whodiffit's question. These runs were cut short: 39 of the search and 43 of the agent, in 15 cases. The mistake was only in the scoring program. All 82 runs were done again after it was corrected, also those that were correct, and the new run counts in the table above, even where it is worse. The mistake had made the agent look clearly better than the search.

| 56 cases, 168 runs each | One AI prompt | Search without AI | AI agent |
| --- | --- | --- | --- |
| Correct diagnosis | 125 runs, 74.4% (66.1 to 82.1) | 108 runs, 64.3% (51.8 to 76.8) | 135 runs, 80.4% (71.4 to 88.7) |
| Correct repair | 115 runs, 68.5% (60.1 to 77.4) | 105 runs, 62.5% (50.0 to 75.0) | 129 runs, 76.8% (69.0 to 83.9) |
| Runs of provable cases with a correct Verified finding | cannot verify | 56.2% (41.7 to 70.8) | 65.3% (52.1 to 77.8) |
| Lead of the agent in correct diagnosis, in points | +6.0 (−4.2 to 15.5) | +16.1 (3.6 to 28.6) | |

**What was labelled Verified, corrected result.** A change is wrongly labelled Verified if it does not really repair the failing setup and break the working one. Extra settings do **not** count as a mistake by this rule, so they are shown too. One run can hold several Verified changes, because whodiffit tries to make a proven change smaller.

| | Search, all | Search, last of each run | Agent, all | Agent, last of each run |
| --- | --- | --- | --- | --- |
| Changes labelled Verified | 114 | 111 | 161 | 135 |
| Exactly the cause | 114 | 111 | 137 | 131 |
| The cause with extra settings | 0 | 0 | 24 | 4 |
| Only a part of the cause | 0 | 0 | 0 | 0 |
| A wrong cause, or another set | 0 | 0 | 0 | 0 |
| **Wrongly labelled Verified** | 0 of 114 (0%) | 0 | 0 of 161 (0%) | 0 |
| Cases with a wrong one in any run | 0 of 56 | | 0 of 56 | |

In the agent's runs, the agent itself named a cause that was correctly Verified in 134 runs, and the search that it can start found it in 1 run. In the other 33 runs nothing was Verified. 24 of these belong to cases that cannot be proven.

**Correct diagnosis for each kind of fault, corrected result.** With eight cases each, these are only examples and not firm results. The [averages with their ranges](../evaluation/results/kinds.md) are in the full results.

| 24 runs each | One AI prompt | Search without AI | AI agent |
| --- | --- | --- | --- |
| One cause | 20 | 24 | 24 |
| Combined causes | 10 | 15 | 21 |
| Independent causes | 24 | 18 | 19 |
| One setting hiding another | 19 | 24 | 22 |
| Intermittent failure | 21 | 21 | 23 |
| Misleading obvious cause | 17 | 18 | 23 |
| Cannot be proven | 14 | 18 | 14 |

**What does not speak for the agent**

- Its lead over the search in correct diagnoses can be chance.
- It took almost twice as long as the search, and it costs money.
- It did not clearly save requests. In the 37 cases in which both proved a right cause at least once, it sent 5.5% fewer (95% range: 11.7% more to 19.3% fewer). This counts only the runs that proved one.
- In the cases that cannot be proven, it more often suspected a wrong cause than the search. It never called one proven.

**What 56 cases can show**

- **All 56 cases are synthetic:** made up and chosen for this project, with the help of AI. They are not a random sample of real failures, so these numbers say nothing about the error rate on real APIs.
- The set is made to show fairly large differences. Smaller ones may not be visible.
- The chance of finding a difference of 25 points is about 71% if two ways disagree on half of the cases, and about 53% if they disagree on three quarters.
- Nothing was wrongly labelled Verified. For cases like these, the true rate could still be about 5%.

**Everything is published:** [the full results](../evaluation/results/README.md) have every case, both groups of cases, every run with its saved steps, the list of the 82 repeated runs, and the checks that were made. The search without AI did exactly the same in all three runs of every case. The AI cost $0.73 for the 504 runs and $0.14 for the 82 repeats, and the runs took about 15 hours together.

### Earlier checks

Two smaller checks were made while whodiffit was built, with the same model. The first check ran from commit `f264dfc` (version 0.1.3), the second from commit `08b162c` (version 0.1.4). Fixes to past cases, the web page, the sample case and the scoring reports came after it, in 0.2.0. They do not change these results: no run used past cases, and the reports made again from the saved runs show the same numbers.

**The same 14 cases, before and after a correction.** In the first check, 8 of the 42 runs of the agent stopped early, all because of one unclear error message. The second check ran after this was corrected.

| 14 cases, 42 runs each | One AI prompt | Search without AI | AI agent |
| --- | --- | --- | --- |
| Correct diagnosis, first check (0.1.3) | 36 | 39 | 36 |
| Correct diagnosis, second check | 35 | 39 | 42 |
| Wrong diagnosis, first check | 6 | 0 | 0 |
| Wrong diagnosis, second check | 7 | 0 | 0 |
| Runs that stopped early, first check | 0 | 0 | 8 |
| Runs that stopped early, second check | 0 | 0 | 0 |

**40 harder cases, second check only.**

| 40 cases, 120 runs each | One AI prompt | Search without AI | AI agent |
| --- | --- | --- | --- |
| Correct diagnosis | 37 | 96 | 78 |
| Wrong diagnosis | 83 | 3 | 25 |
| Of these: the right cause with extra settings | 8 | 3 | 11 |
| No cause named, although there was one | 0 | 21 | 17 |
| Runs that stopped early | 0 | 30 | 40 |
| Requests to the tested API, average | 35 | 320 | 360 |
| Cost of the AI, average | $0.001 | none | $0.005 |
| Time, average | 12 s | 32 s | 76 s |

- **The agent was worse than the search without AI on the harder cases:** 65% against 80% right, a difference of 15 points (95% range: 1 to 29 points). On the first 14 cases it was slightly better: 100% against 93% (range of the difference: 0 to 14 points).
- **It did not reliably save requests.** In the 20 harder cases that both solved in every run, it sent about as many (1% fewer). In all 26 in which both proved a right cause at least once, it sent 20% more in those runs. Its first idea was right in only 21% of the runs, and in 26 of the 42 runs without the right answer it ran out of requests.
- **It was much better than one AI prompt,** which was right in 31% of the runs on the harder cases.

**What was labelled Verified, second check.** A change is wrongly labelled Verified if it does not really repair the failing setup and break the working one. This rule was fixed before the runs. It does **not** count extra settings as a mistake, so they are shown here too. One run can hold several Verified changes, because whodiffit tries to make a proven change smaller.

| | Search, 14 cases | Agent, 14 cases | Search, 40 cases | Agent, 40 cases |
| --- | --- | --- | --- | --- |
| Changes labelled Verified | 36 | 38 | 78 | 108 |
| Exactly the cause | 36 | 36 | 78 | 69 |
| The cause with extra settings | 0 | 2 | 0 | 39 |
| Only a part of the cause, or a wrong one | 0 | 0 | 0 | 0 |
| **Wrongly labelled Verified** | 0 | 0 | 0 | 0 |
| Runs with a Verified answer | 36 of 42 | 36 of 42 | 78 of 120 | 75 of 120 |
| Runs whose final Verified answer held extra settings | 0 | 0 | 0 | 7 |

In the other runs with extra settings, a smaller Verified change followed that was exactly the cause. In these 7 runs, the requests ran out first. Their reports say "Verified, may not be minimal". The table of the 40 harder cases counts them as wrong diagnoses.

**What this does not show.** All cases are made up. The first 14 were used while whodiffit was built. The 40 harder ones were written for this project before whodiffit ran on them, so they are not an independent test either. The results say nothing certain about failures of real APIs. That nothing was wrongly labelled Verified does not mean that it cannot happen.

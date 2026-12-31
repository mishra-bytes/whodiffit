# whodiffit

**It works there. It fails here. whodiffit?**

`whodiffit` is an open-source AI agent that finds why an API integration works in one setup but fails in another.

> **Status:** Version 1.0.0. The search without AI and the AI agent both work from the command line. A local web page shows the saved cases and follows a running one. [How well it works](#how-well-it-works) has the measured results, all of them on made-up cases. [Which one to use](#with-or-without-ai) says when each way fits. [What's new](CHANGELOG.md) lists the changes of each version.



https://github.com/user-attachments/assets/635839f0-5df9-4e31-ac49-b20fef1877ec



## The problem

A call works in Postman, but the same call from your code gets a 401 or 403. Or it works in the test environment and fails in production.

Comparing the two setups shows what is different: a header, a permission, a setting. Often there are several differences, and the comparison does not say which one broke the call. So people change one thing after another and guess.

`whodiffit` tests the differences instead of guessing. It cannot solve every such case: it can only prove a cause that it can change and test. [Known limits](#known-limits) says more.

## How it works

1. **Load** one working setup and one failing setup.
2. **Compare** them, and let the AI agent suggest a cause using the differences, logs and documentation.
3. **Test** the suggestion. Change one setting or a group of settings, and repeat the test to determine whether the change causes or resolves the failure.
4. **Repeat** until the cause is proven, or report that it could not be proven.
5. **Report** the findings with evidence.

## The main rule

**AI suggests. Only repeatable tests verify.**

The agent cannot approve its own answer. A separate test runner labels each finding:

| Label | Meaning |
| --- | --- |
| **Verified** | Proven by repeated tests |
| **Ruled out** | This exact change was tested and is not the cause. It can still be a part of a larger one. |
| **Unconfirmed** | Suspected, but not proven |
| **Not testable** | Cannot be changed or tested from here |

## What a result looks like

This is a shortened, real report. It is the first [sample case](examples/README.md), run without AI. Customer 7002 cannot list orders, and customer 7001 can. The two setups differ in a permission, a currency and a region.

> **Result: a cause is Verified.** It is cause 1, with difference 1. This change repaired the failing setup and broke the working one in both rounds, under the conditions tested.

| Test | Setup | Changed | Before | With the change | After it was put back |
| --- | --- | --- | --- | --- | --- |
| Repair, round 1 | failing | `orders_read` = true | 3 failures | 3 passes | 3 failures |
| Break, round 1 | working | `orders_read` = false | 3 passes | 3 failures | 3 passes |
| Repair, round 2 | failing | `orders_read` = true | 3 failures | 3 passes | 3 failures |
| Break, round 2 | working | `orders_read` = false | 3 passes | 3 failures | 3 passes |

A failure here is always the same one: status 403 with the code `permission_missing`. The report also lists every other test, and what was not tested.

## What is built

- [x] AI agent that runs the investigation (it works, but has no clear lead over the search without AI in correct diagnoses)
- [x] Loader for working and failing setups
- [x] Comparison of their differences
- [x] Safe test runner, and a search without AI
- [x] Log and document reader (used by the agent, so not yet by a command)
- [x] SQLite database of past cases (used by the agent, if you allow it)
- [x] Report writer
- [x] Command line
- [x] Local web page that only reads
- [x] Practice API with planted faults

## With or without AI

- **Without AI (`--no-ai`)** has no AI cost and is faster on average. It needs no key of an AI provider, and sends nothing to an AI model.
- **With the AI agent**, a correct cause was proven more often: in 135 of 144 runs of the provable cases (93.8%), against 111 of 144 (77.1%) without AI. It took about twice as long, and the AI cost less than half a cent for each case on average. Its lead in correct diagnoses, proven or not, is not clear.

These numbers come from [56 made-up cases](#how-well-it-works).

## Try it with a sample case

You need [uv](https://docs.astral.sh/uv/) and macOS or Linux. Clone or download this project, and open both terminals in its folder. Only the installation needs the internet, for Python and the packages. The sample case sends requests only to the practice API on your computer, and every credential is made up.

1. In one terminal, install the packages and start the practice API. It prints its port and keeps running until you press Ctrl-C.

   ```bash
   uv sync --locked
   mkdir -p my-cases
   uv run python -m practice_api examples/missing-permission/practice-api.toml my-cases/requests.jsonl
   ```

2. In a second terminal, copy the case. Then open `my-cases/first-case/case.toml` and replace `8000` in both addresses with the port from step 1.

   ```bash
   cp -R examples/missing-permission/case my-cases/first-case
   ```

3. Give the two made-up credentials, look at what would happen, and run the case. `whodiffit` asks before it sends anything.

   ```bash
   export CUSTOMER_A_TOKEN=made-up-token-for-7001
   export CUSTOMER_B_TOKEN=made-up-token-for-7002
   uv run whodiffit check my-cases/first-case
   uv run whodiffit run my-cases/first-case --no-ai
   ```

The report names the cause, how it was proven, and what was put back afterwards. [`examples/`](examples/README.md) has a second case, in which two causes work together.

## Commands

| Command | What it does |
| --- | --- |
| `uv run whodiffit check FOLDER` | Checks a case folder and lists the differences. It sends nothing. |
| `uv run whodiffit run FOLDER --no-ai` | Finds the cause without AI, and writes a report |
| `uv run whodiffit run FOLDER` | The same, with the AI agent |
| `uv run whodiffit report NUMBER` | Shows the saved report of a case |
| `uv run whodiffit web` | Opens a local web page with all cases and their reports. It only reads, and stops with Ctrl-C. |
| `uv run whodiffit restore NUMBER` | If a run was cut off while something was changed: shows what to put back, and then checks it |

Cases are saved in `~/.whodiffit`, on your computer only.

## Your own case

Copy `examples/missing-permission/case` into `my-cases/`, which Git ignores, and change these three files:

- `working.json`: the settings, the request and the last reply of the setup that works
- `failing.json`: the same for the setup that fails
- `case.toml`: the addresses, how to tell a pass from the failure, and what may be changed. The [sample](examples/missing-permission/case/case.toml) explains the fields that most cases need.

Delete the sample's files in `logs/` and `docs/`, or put your own there. Then run `whodiffit check` on the folder. It sends nothing, and tells you what is missing.

- Use a test environment. whodiffit repeats requests, changes settings and puts them back. If it cannot confirm that a setting is back, it stops using that target and tells you what to put back.
- Write only the **names** of the environment variables with your credentials into the case, never a password, a token or a key.
- Name everything that may be changed, and how it is put back. What you leave out is not changed, and so it cannot be proven.

## With the AI agent

This part costs money. A case stops before the AI use that whodiffit measures can cost more than $2. You can change this limit in `case.toml`, and it is not a promise about the bill of the provider. With the made-up cases, a case cost half a cent or less on average, and none cost much more than one cent. Set `ANTHROPIC_API_KEY` to a key of the Anthropic API and leave out `--no-ai`. Before the first AI call, `whodiffit` hides the secrets that it recognises, offers to show you the text from your files, and asks you for each kind of data. New replies of your API are sent too, if you allow it. They cannot be shown before, because they do not exist yet.

If you have finished cases with the same API, endpoint, status and error code, `whodiffit` asks whether the agent may see them. This is off unless you say yes, because an old case can hold data of another customer. You see the newest five by name and date, can read what would be sent, and choose each one. An old case is only a hint. It never proves anything.

## Safety by design

- Tests run only in environments you approve.
- Requests that change data need your approval.
- Secrets that whodiffit recognises are hidden before anything is saved, shown or sent to an AI model. What it can miss is under [Known limits](#known-limits).
- The web page can be reached only from your own computer, loads nothing from the internet and changes nothing. Another person who is signed in to the same computer at the same time could open it, so use `report` on a shared computer.

## Updating

Get the new version, and run `uv sync --locked` again. If the form of the saved cases has changed, the next `run` or `restore` upgrades them. It first saves a copy next to them in `~/.whodiffit` and tells you its name. If the upgrade fails, nothing is changed. After such an upgrade, an older version refuses to open the cases.

## Reporting a security problem

Please do not open a public issue. [Report it in private on GitHub](https://github.com/mishra-bytes/whodiffit/security/advisories/new), without real credentials or customer data.

## Known limits

- **Hiding secrets can also hide a clue.** Nobody can tell whether `expired` in `token: expired` is a status or a password, so everything in such a place is hidden, without exceptions. If your failure depends on such a word, look at the original log. The pass and failure checks still work with hidden values.
- It cannot find every secret in free text. You can list more values to hide, with `hidden_values` in `case.toml`.
- **A key that you encode by hand together with other text is not recognised.** An example is the Base64 form of `name:key`, written into a header in a case. This is also true for the key of the AI provider. So never write a real key into a case.
- **Damaged JSON with a secret in it is not saved in full.** If JSON has a mistake, nobody can tell where a secret in it ends. So everything after the first secret field is left out, up to the end of that JSON. If the JSON just stops at the end of a line, the lines after it can belong to the secret too. They are left out up to the first line that clearly starts something new, such as a line with a time or a log level. A name that ends in `:left-out` stands in its place, and the report says so. Damaged text of another kind, such as a Python dictionary with a missing quotation mark, can still show a secret.
- If you press Ctrl-C while a setting is just being put back, whodiffit does not send that request twice. The setting can then stay changed, and `whodiffit restore` helps you to put it back.
- The search in logs finds a letter with one accent whether or not you type the accent. It finds a letter with two accents, or a word right next to a new emoji, only as it is written in the file.
- **A failure without any reply, such as a timeout, cannot be investigated yet.** The case needs a last reply from both setups.
- Past cases are found only by an exact match, and everything that the failure must have in its reply has to be the same. A case that was saved by a version before 0.1.2 is not found, because the error code was not saved with it.
- It cannot prove a cause that it cannot change, such as a hidden setting at the API provider.

## How well it works

**In short:** on 56 made-up cases, the AI agent gave the correct diagnosis clearly more often than one AI prompt. Its lead over the search without AI is **not clear**, and it is slower. It did prove a right cause clearly more often than the search.

Three ways to find the cause were compared, with the AI model Claude Haiku 5.5:

- **One AI prompt:** the model sees the differences, logs and documents once, and answers. It tests nothing.
- **Search without AI:** `--no-ai`. The test runner tries the differences in a fixed order.
- **AI agent:** whodiffit as described above.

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

**Correct diagnosis for each kind of fault, corrected result.** With eight cases each, these are only examples and not firm results. The [averages with their ranges](evaluation/results/kinds.md) are in the full results.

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

**Everything is published:** [the full results](evaluation/results/README.md) have every case, both groups of cases, every run with its saved steps, the list of the 82 repeated runs, and the checks that were made. The search without AI did exactly the same in all three runs of every case. The AI cost $0.73 for the 504 runs and $0.14 for the 82 repeats, and the runs took about 15 hours together.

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

## Who it is for

Technical support engineers and developers who work with API integrations.

## Licence

Copyright (c) 2026 Aditya Mishra

`whodiffit` is under the [GNU Affero General Public License, version 3 only](LICENSE) (AGPL-3.0).

For a commercial licence without the AGPL's conditions, contact me through my [GitHub profile](https://github.com/mishra-bytes).

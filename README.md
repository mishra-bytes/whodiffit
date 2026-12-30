# whodiffit

**It works there. It fails here. whodiffit?**

`whodiffit` is an open-source AI agent that finds why an API integration works in one setup but fails in another.

> **Status:** Early development. The search without AI and the AI agent both work from the command line. A local web page shows the saved cases and follows a running one. [How well it works](#how-well-it-works) has the measured results, all of them on made-up cases. On 40 harder cases, the search without AI gave the correct diagnosis more often than the AI agent, and it is free. So start with `--no-ai`. [What's new](CHANGELOG.md) lists the changes of each version.

## The problem

The same API works for customer A but fails for customer B. Their settings, permissions and requests can all differ. Support engineers often check these by hand and end up guessing at the cause.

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

- [x] AI agent that runs the investigation (it works, but it is not better than the search without AI)
- [x] Loader for working and failing setups
- [x] Comparison of their differences
- [x] Safe test runner, and a search without AI
- [x] Log and document reader (used by the agent, so not yet by a command)
- [x] SQLite database of past cases (used by the agent, if you allow it)
- [x] Report writer
- [x] Command line
- [x] Local web page that only reads
- [x] Practice API with planted faults

## Try it with a sample case

You need [uv](https://docs.astral.sh/uv/) and macOS or Linux. Nothing here leaves your computer, and every credential is made up.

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

This part costs money. A case stops before the AI use that whodiffit measures can cost more than $2. You can change this limit in `case.toml`, and it is not a promise about the bill of the provider. In the checks with made-up cases, a case cost half a cent on average, and none cost much more than one cent. Set `ANTHROPIC_API_KEY` to a key of the Anthropic API and leave out `--no-ai`. Before anything is sent to the AI model, `whodiffit` hides the secrets, shows you what it would send, and asks you.

If you have finished cases with the same API, endpoint, status and error code, `whodiffit` asks whether the agent may see them. This is off unless you say yes, because an old case can hold data of another customer. You see the newest five by name and date, can read what would be sent, and choose each one. An old case is only a hint. It never proves anything.

## Safety by design

- Tests run only in environments you approve.
- Requests that change data need your approval.
- Secrets that whodiffit recognises are hidden before anything is saved, shown or sent to an AI model. What it can miss is under [Known limits](#known-limits).
- The web page can be reached only from your own computer, loads nothing from the internet and changes nothing. Another person who is signed in to the same computer at the same time could open it, so use `report` on a shared computer.

## Updating

Get the new version, and run `uv sync --locked` again. If the form of the saved cases has changed, the next `run` or `restore` upgrades them. It first saves a copy next to them in `~/.whodiffit` and tells you its name. If the upgrade fails, nothing is changed. An older version refuses cases that a newer one has saved.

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

Two checks with the real AI model (Claude Haiku 5.5) compared three ways to find the cause:

- **One AI prompt:** the model sees the differences, logs and documents once, and answers. It tests nothing.
- **Search without AI:** `--no-ai`. The test runner tries the differences in a fixed order.
- **AI agent:** whodiffit as described above.

Each case ran three times with each of them. A diagnosis is correct only if it is exactly one of the answers that were listed for the case before the runs, without extra settings. A case with several causes has several right answers. In a few cases the cause is hidden at the API provider, and then only "none of these differences" is right.

**Which code was measured:** the first check ran from commit `f264dfc` (version 0.1.3), the second from commit `08b162c` (version 0.1.4). Fixes to past cases, the web page, the sample case and the scoring reports came after it, in 0.2.0. They do not change these results: no run used past cases, and the reports made again from the saved runs show the same numbers.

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

**What this does not show.** All cases are made up. The first 14 were used while whodiffit was built. The 40 harder ones were written for this project before whodiffit ran on them, so they are not an independent test either. The results say nothing certain about failures of real APIs. That nothing was wrongly labelled Verified does not mean that it cannot happen. A separate set of 56 new cases will be scored before version 1.0.0. That result will sort every Verified change in the same way: exactly the cause, with extra settings, only a part of the cause, or a wrong one, for all of them and for the last one of each run. The rule for "wrongly labelled Verified" stays the same.

## Who it is for

Technical support engineers and developers who work with API integrations.

## Licence

[MIT](LICENSE)

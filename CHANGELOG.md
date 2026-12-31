# What's new

The README says [when to use the AI agent and when to use `--no-ai`](README.md#with-or-without-ai).

## 1.0.0

Release date: 1 January 2027.

**The final scoring.** 56 new made-up cases compared the AI agent, the search without AI and one AI prompt. It measured commit `7998551`.

- Correct diagnosis: the agent in 146 of 168 runs, the search in 138 and one AI prompt in 125. The agent's lead over the search is not clear.
- In the provable cases, the agent proved a correct cause in 135 of 144 runs (93.8%), and the search in 111 (77.1%). The agent took about twice as long.
- Nothing was wrongly labelled Verified. 24 of the agent's 161 Verified changes held extra settings, and in 4 runs this was the final answer.
- A mistake in the scoring program had cut 82 runs short. It is corrected, and these runs were done again. Both results are in [`evaluation/results/`](evaluation/results/README.md).

**The web page has a new design.** It was made after commit `7998551`, and changes only the web page. The AI agent, the test engine, the database and the logic of the command line are the same as in the final scoring.

**Licence.** The licence is now AGPL-3.0. Earlier commits were under MIT.

**Reviews.** Reading logs and documents, the loop of the AI agent, and past cases had fresh internal reviews. They had no external independent review.

## 0.2.0

**The AI agent is measured with the real AI model**, on the first 14 practice cases and on 40 harder ones. The results and what they do not show are in the README under "How well it works". On the harder cases, the search without AI gave the correct diagnosis in 96 of 120 runs, the agent in 78, and one AI prompt in 37. Every change labelled Verified (114 by the search, 146 by the agent) really repaired one setup and broke the other. But 41 of the agent's 146 held extra settings that are not part of the cause, and in 7 runs this was the final answer.

These results come from commit `08b162c` (version 0.1.4). The corrections below came after it and do not change them.

**Corrected after the check**

- The empty web page suggested a command that uses the paid AI. It now suggests the search without AI.
- Two different failures could count as the same for past cases, if they differed only in what `exists` asks for. Now this is compared too.
- The sample case suggested `timeout = true` for a failure without a reply. Such a case is always refused. The sample and the README now say so.
- The scoring program: it writes no report if a case was added, removed or changed after the first run, compares nothing while runs are missing, and takes a folder for the results that is named from the current one.

**Reviews.** Reading logs and documents, the loop of the AI agent, and past cases had fresh internal reviews. They had no external independent review.

## 0.1.4

**New**

- **The page of a running case shows new results by itself.** New tests, labels and steps of the AI agent appear within a few seconds, and the report when the case ends. If whodiffit stops, the page says that it is no longer up to date.
- **The saved cases as JSON**, for your own scripts: the addresses are in `docs/ARCHITECTURE.md` section 14.
- **40 harder practice cases** for the scoring program, next to the first 14. How whodiffit does on them is not measured yet.

**Corrected**

- **The AI agent stopped too early in some cases.** It asked for a test before it had saved the cause, and the answer did not say what was missing. Now it does. This is tested only with prepared replies so far.
- **A password with a quotation mark or a backslash in it could stay visible**, if a log contained it escaped more than once, such as JSON inside JSON. It is now hidden. This was possible in every earlier version.

**First check with the real AI model** (version 0.1.3, 14 made-up cases, three runs each)

| | One AI prompt | Search without AI | AI agent |
| --- | --- | --- | --- |
| Correct diagnosis | 36 of 42 | 39 of 42 | 36 of 42 |
| Wrong diagnosis | 6 of 42 | 0 of 42 | 0 of 42 |
| Wrongly labelled Verified | cannot verify | 0 | 0 |

The agent is not shown to be better than the search without AI. These cases were used while whodiffit was built, so they say nothing about failures of real APIs.

**Reviews.** Reading logs and documents, the loop of the AI agent, and past cases had fresh internal reviews, and what they found is corrected. They had no external independent review.

## 0.1.3

**New**

- **A local web page.** `whodiffit web` opens a list of all cases, and a page for each case: its causes, the four tests that prove each one, the report word for word, and the steps of the AI agent. It can be reached only from your own computer, loads nothing from the internet and changes nothing.
- **Upgrades keep your cases.** If a later version changes how cases are saved, `run` and `restore` upgrade them and keep a copy first. If that fails, nothing is changed.
- **Two sample cases** in `examples/`, with made-up data. The first one explains the fields of `case.toml`.
- **A longer README:** all commands, your own case, updating, and reporting a security problem.
- **An installation check.** Every change is tested as a package in an empty environment.

**Corrected**

- With a full disk, healthy cases were called damaged, and `run` offered to start a new record. It now says that nothing can be written, and changes nothing.

**Not finished:** the page of a running case does not update itself. Load it again to see what is new.

## 0.1.2

**New**

- **Past cases.** The AI agent can look at finished cases with the same API, endpoint, status and error code. It is off unless you turn it on, and you choose each case by name and date after you could read what would be sent. Only the name, the date, the causes with their labels and the names of the settings can be sent. An old case is a hint and never a proof.

Cases saved by earlier versions are not found, because the error code was not saved with them.

**Not built yet:** the web page.

## 0.1.1

**New**

- **The AI agent.** It reads the differences, logs and documents, suggests causes and asks for tests. It uses Claude Haiku 5.5. So far it was tested only with prepared replies, **never with the real model**.
- **Hard limits on money.** The highest possible cost of each AI call is reserved before it is sent. A case can cost at most $2.
- **A search in logs and documents**, with the file and line of each quote.
- **A scoring program** that compares the agent, one AI prompt, and the search without AI.
- **The key of the AI provider is kept apart.** It is refused in every request to the tested API, and hidden in everything that is saved, shown or sent.

**Corrected since 0.1.0**

- **Secrets could be saved or shown in part** in text with JSON in it, such as a plain-text reply. This happened if the secret was in a list or an object, or if it had a quotation mark in it and the JSON was itself inside a text. It could also show an ID with accents, if the letters were stored in the other of the two Unicode forms, the key after an unusual sign-in word, such as `Authorization: ApiKey ...`, a password that starts with a word such as `true-`, and a known value that a web address writes in an unusual way. The IDs under `resources` in `case.toml` were never hidden. If any of this fits your API, treat the cases and reports saved by 0.1.0 as if they held secrets.
- **Ctrl-C could very rarely leave a setting changed**, if it was pressed in the instant in which something was saved during a test. It now waits until that is complete. If something may still be changed, whodiffit names it and shows the command that helps you to put it back.
- A log that cannot be read is now found before the first request is sent.

**Not built yet:** past cases and the web page.

## 0.1.0

Compares a working and a failing setup, searches for the cause without AI, proves it with repeated tests in both directions, undoes every change and writes a report.

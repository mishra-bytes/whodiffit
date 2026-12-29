# What's new

The AI agent works with the real AI model, but it is not shown to be better than the search without AI yet. If in doubt, use `--no-ai`.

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
| Right cause named | 36 of 42 | 39 of 42 | 36 of 42 |
| Wrong cause named | 6 of 42 | 0 of 42 | 0 of 42 |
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

- **Secrets could be saved or shown in part.** This was possible in text with JSON in it, for IDs with accents, after unusual sign-in words, and for the IDs under `resources`. The details are in the README under "Known limits". If you used 0.1.0 with such an API, treat its saved cases and reports as if they held secrets.
- **Ctrl-C could very rarely leave a setting changed.** It now waits until what is being saved is complete. If something may still be changed, whodiffit names it and shows the command that helps you to put it back.
- A log that cannot be read is now found before the first request is sent.

**Not built yet:** past cases and the web page.

## 0.1.0

Compares a working and a failing setup, searches for the cause without AI, proves it with repeated tests in both directions, undoes every change and writes a report.

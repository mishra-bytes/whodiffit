# whodiffit

**It works there. It fails here. whodiffit?**

`whodiffit` is an open-source AI agent that finds why an API integration works in one setup but fails in another.

> **Status:** Early development. The search without AI works from the command line. The AI agent is connected to Claude Haiku 5.5, but so far it was tested only with prepared replies, never with the real model. The web page is not built yet. [What's new](CHANGELOG.md) lists the changes of each version.

## The problem

The same API works for customer A but fails for customer B. Their settings, permissions and requests can all differ. Support engineers often check these by hand and end up guessing at the cause.

## How it will work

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
| **Ruled out** | Tested, and not the cause |
| **Unconfirmed** | Suspected, but not proven |
| **Not testable** | Cannot be changed or tested from here |

## Planned features

- [ ] AI agent that runs the investigation (built, but not tried with a real AI model yet)
- [x] Loader for working and failing setups
- [x] Comparison of their differences
- [x] Safe test runner, and a search without AI
- [x] Log and document reader (used by the agent, so not yet by a command)
- [x] SQLite database of past cases (used by the agent, if you allow it)
- [x] Report writer
- [x] Command line
- [ ] Local web page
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

`uv run whodiffit report 1` shows the report of case 1 again. Cases are saved in `~/.whodiffit`. [`examples/`](examples/README.md) has the sample cases and says how to write your own. If a run is cut off while something is changed, `uv run whodiffit restore 1` shows you what to put back and then checks it.

### With the AI agent

This part was not tried with a real AI model yet. It costs money, at most $2 for each case. Set `ANTHROPIC_API_KEY` to a key of the Anthropic API and leave out `--no-ai`. Before anything is sent to the AI model, `whodiffit` hides the secrets, shows you what it would send, and asks you.

If you have finished cases with the same API, endpoint, status and error code, `whodiffit` asks whether the agent may see them. This is off unless you say yes, because an old case can hold data of another customer. You see the newest five by name and date, can read what would be sent, and choose each one. An old case is only a hint. It never proves anything.

## Safety by design

- Tests run only in environments you approve.
- Requests that change data need your approval.
- Secrets are removed before anything is sent to an AI model.

## Known limits

- **Hiding secrets can also hide a clue.** Nobody can tell whether `expired` in `token: expired` is a status or a password, so everything in such a place is hidden, without exceptions. If your failure depends on such a word, look at the original log. The pass and failure checks still work with hidden values.
- It cannot find every secret in free text. You can list more values to hide.
- **A key that you encode by hand together with other text is not recognised.** An example is the Base64 form of `name:key`, written into a header in a case. This is also true for the key of the AI provider. So never write a real key into a case.
- **Damaged JSON with a secret in it is not saved in full.** If JSON has a mistake, nobody can tell where a secret in it ends. So everything after the first secret field is left out, up to the end of that JSON. If the JSON just stops at the end of a line, the lines after it can belong to the secret too. They are left out up to the first line that clearly starts something new, such as a line with a time or a log level. A name that ends in `:left-out` stands in its place, and the report says so. Damaged text of another kind, such as a Python dictionary with a missing quotation mark, can still show a secret.
- **Version 0.1.0 can show part of a secret** in text that has JSON in it, such as a plain-text reply. This happens if the secret is in a list or an object, or if it has a quotation mark in it and the JSON is itself inside a text. It can also show an ID with accents, if the letters are stored in the other of the two Unicode forms. In such text, it can also show the key after an unusual sign-in word, such as `Authorization: ApiKey ...`, a password that starts with a word such as `true-`, and a known value that a web address writes in an unusual way. The IDs under `resources` in `case.toml` were never hidden. This is corrected in later versions. If any of this fits your API, treat the cases and reports saved by 0.1.0 as if they held secrets.
- **In version 0.1.0, Ctrl-C can very rarely leave a setting changed.** This happens if it is pressed in the instant in which something is saved during a test. No report is written then. The change is still recorded, so the next run refuses this target until `whodiffit restore` shows that it is put back. This is corrected in later versions.
- If you press Ctrl-C while a setting is just being put back, whodiffit does not send that request twice. The setting can then stay changed, and `whodiffit restore` helps you to put it back.
- The search in logs finds a letter with one accent whether or not you type the accent. It finds a letter with two accents, or a word right next to a new emoji, only as it is written in the file.
- Past cases are found only by an exact match. A case that was saved by a version before 0.1.2 is not found, because the error code was not saved with it.
- It cannot prove a cause that it cannot change, such as a hidden setting at the API provider.

## Who it is for

Technical support engineers and developers who work with API integrations.

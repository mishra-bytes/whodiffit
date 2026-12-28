# whodiffit

**It works there. It fails here. whodiffit?**

`whodiffit` is an open-source AI agent that finds why an API integration works in one setup but fails in another.

> **Status:** Early development. The search without AI works from the command line. The AI agent, past cases and the web page are not built yet.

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

- [ ] AI agent that runs the investigation
- [x] Loader for working and failing setups
- [x] Comparison of their differences
- [x] Safe test runner, and a search without AI
- [ ] Log and document reader
- [ ] SQLite database of past cases
- [x] Report writer
- [x] Command line
- [ ] Local web page
- [x] Practice API with planted faults

## Try it with a practice case

You need [uv](https://docs.astral.sh/uv/) and macOS or Linux. Nothing here leaves your computer, and every credential is made up.

1. In one terminal, install the packages and start the practice API. It prints its port and keeps running until you press Ctrl-C.

   ```bash
   uv sync --locked
   mkdir -p my-cases
   uv run python -m practice_api practice_api/cases/development/case-012/fault.toml my-cases/requests.jsonl
   ```

2. In a second terminal, copy the case. Then open `my-cases/case-012/case.toml` and replace `8000` in both addresses with the port from step 1.

   ```bash
   cp -R practice_api/cases/development/case-012/case my-cases/case-012
   ```

3. Give the two made-up credentials, look at what would happen, and run the case. `whodiffit` asks before it sends anything.

   ```bash
   export CUSTOMER_A_TOKEN=made-up-token-for-12001
   export CUSTOMER_B_TOKEN=made-up-token-for-12002
   uv run whodiffit check my-cases/case-012
   uv run whodiffit run my-cases/case-012 --no-ai
   ```

`uv run whodiffit report 1` shows the report of case 1 again. Cases are saved in `~/.whodiffit`. If a run is cut off while something is changed, `uv run whodiffit restore 1` shows you what to put back and then checks it.

## Safety by design

- Tests run only in environments you approve.
- Requests that change data need your approval.
- Secrets are removed before anything is sent to an AI model.

## Known limits

- **Hiding secrets can also hide a clue.** Nobody can tell whether `expired` in `token: expired` is a status or a password, so everything in such a place is hidden, without exceptions. If your failure depends on such a word, look at the original log. The pass and failure checks still work with hidden values.
- It cannot find every secret in free text. You can list more values to hide.
- It cannot prove a cause that it cannot change, such as a hidden setting at the API provider.

## Who it is for

Technical support engineers and developers who work with API integrations.

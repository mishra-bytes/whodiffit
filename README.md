# whodiffit

**It works there. It fails here. whodiffit?**

`whodiffit` is an open-source AI agent that finds why an API integration works in one setup but fails in another.

> **Status:** Early development. Nothing is ready to install yet. This page describes what is being built.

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
- [ ] Loader for working and failing setups
- [ ] Comparison of their differences
- [ ] Safe test runner
- [ ] Log and document reader
- [ ] SQLite database of past cases
- [ ] Report writer
- [ ] Command line and local web page
- [ ] Practice API with planted faults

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
